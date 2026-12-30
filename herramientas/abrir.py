"""Abre la sala con agentes reales y tus historias ya cargadas. Tú solo apruebas.

Uso: python herramientas/abrir.py HISTORIAS [--entregas CARPETA] [--simulado]

- Enciende Docker si está apagado y construye la imagen si falta.
- Abre el navegador con la clave ya puesta.
- Carga cada archivo .md de HISTORIAS como una tarea. Ninguna empieza sin que la apruebes.
- Deja en CARPETA un informe de cada tarea y el código que cambió.
"""

import argparse
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

from plataforma import __main__ as plataforma
from plataforma.adaptadores.bitacora_sqlite import BitacoraSqlite
from plataforma.adaptadores.repositorio_git import RepositorioGit
from plataforma.aplicacion.puertos import Publicado
from plataforma.dominio import Tarea

RAIZ = Path(__file__).parents[1]
SALA = "http://127.0.0.1:8765"
INICIATIVA = "lm-dev"
IMAGEN = "taller-dotnet10"
MODELO = "claude-sonnet-5-6"


def revisar_sesion() -> None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        raise SystemExit("Hay una ANTHROPIC_API_KEY definida y se cobraría a la API. Quítala.")


def leer_historia(ruta: str) -> tuple[str, str]:
    archivo = Path(ruta)
    if not archivo.is_file():
        raise SystemExit(f"No encuentro la historia {archivo}")
    return archivo.stem, archivo.read_text(encoding="utf-8-sig")


def _responde(*orden: str) -> bool:
    try:
        return subprocess.run(orden, capture_output=True, timeout=30, check=False).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def preparar_docker() -> None:
    if not _responde("docker", "info"):
        programa = Path(os.environ.get("PROGRAMFILES", ""), "Docker/Docker/Docker Desktop.exe")
        if not programa.is_file():
            raise SystemExit("Docker no responde. Ábrelo y vuelve a intentar.")
        print("Enciendo Docker Desktop. La primera vez tarda un par de minutos.", flush=True)
        subprocess.Popen([str(programa)])
        limite = time.monotonic() + 240
        while not _responde("docker", "info"):
            if time.monotonic() > limite:
                raise SystemExit("Docker no terminó de encender. Ábrelo y vuelve a intentar.")
            time.sleep(4)
    if not _responde("docker", "image", "inspect", IMAGEN):
        print("Construyo la imagen de .NET. Solo pasa una vez.", flush=True)
        orden = ["docker", "build", "-t", IMAGEN, str(RAIZ / "talleres" / "dotnet10")]
        if subprocess.run(orden, check=False).returncode:
            raise SystemExit("No se pudo construir la imagen de .NET.")


class Entregas:
    """Escribe lo que pasó con cada tarea en archivos que se pueden abrir sin la sala."""

    def __init__(
        self, bitacora: BitacoraSqlite, carpeta: Path, cambio: Callable[[Tarea], str]
    ) -> None:
        self._bitacora = bitacora
        self._carpeta = carpeta
        self._cambio = cambio
        self._avisos: dict[str, list[Publicado]] = {}

    def actualizar(self) -> None:
        for id in self._bitacora.tareas():
            avisos = self._avisos.setdefault(id, [])
            nuevos = []
            while pagina := self._bitacora.desde(id, avisos[-1].numero if avisos else 0):
                nuevos += pagina
                avisos += pagina
            if nuevos:
                self._escribir(self._bitacora.leer(id), avisos)

    def _escribir(self, t: Tarea, avisos: list[Publicado]) -> None:
        carpeta = self._carpeta / t.id
        carpeta.mkdir(parents=True, exist_ok=True)
        lineas = [
            f"# {t.id}",
            f"Estado: {t.estado}",
            f"Costo: {t.costo} de {t.limites.costo} USD estimados",
            f"Tiempo: {t.segundos} de {t.limites.segundos} segundos",
            f"Fallos: {t.fallos} de {t.limites.fallos}",
            f"Commit: {t.commit or 'ninguno'}",
        ]
        if t.plan:
            lineas += ["", "## Plan", "", self._bitacora.leer_texto(t.plan)]
        lineas += ["", "## Bitácora", ""]
        for a in avisos:
            quien = a.datos.get("agente") or a.tipo.removeprefix("tarea.")
            campos = ("texto", "resultado", "detalle", "motivo", "comentario", "costo")
            que = ". ".join(a.datos[c] for c in campos if a.datos.get(c, "0") not in ("", "0"))
            lineas.append(f"- {a.momento:%H:%M:%S} {quien}: {que}")
        if t.commit and (cambio := self._cambio(t)):
            (carpeta / "cambio.diff").write_text(cambio, encoding="utf-8", newline="\n")
        (carpeta / "informe.md").write_text("\n".join(lineas) + "\n", encoding="utf-8")


def _cambio(datos: Path, t: Tarea) -> str:
    carpeta = datos / "repos" / f"{t.repo.replace('/', '__')}.git"
    if not t.commit or not (carpeta / "HEAD").exists():
        return ""
    repo = RepositorioGit(carpeta, "")
    try:
        return repo.diferencia(repo.base(t.codigo), t.commit)
    except subprocess.CalledProcessError:
        return ""  # Un commit simulado no existe en git.


def pedir(ruta: str, clave: str, cuerpo: dict[str, str] | None = None) -> Any:
    peticion = urllib.request.Request(
        f"{SALA}/api{ruta}",
        data=json.dumps(cuerpo).encode() if cuerpo else None,
        headers={
            "Authorization": f"Bearer {clave}",
            "Content-Type": "application/json",
            "Idempotency-Key": secrets.token_hex(8),
        },
    )
    # Sin proxy: es esta misma computadora.
    abridor = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with abridor.open(peticion, timeout=10) as respuesta:
        return json.load(respuesta)


def cargar(historias: Path, clave: str) -> None:
    """Crea las tareas que falten. Quedan esperando tu aprobación."""
    existentes = {t["codigo"] for t in pedir("/tareas", clave) if t["iniciativa"] == INICIATIVA}
    for archivo in sorted(historias.glob("*.md")):
        codigo, texto = leer_historia(str(archivo))
        if codigo in existentes or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", codigo):
            continue
        datos = {"iniciativa": INICIATIVA, "codigo": codigo, "historia": texto, "riesgo": "medio"}
        pedir("/tareas", clave, datos)
        print(f"Cargué {codigo}. Espera tu aprobación en la sala.", flush=True)


def _acompanar(historias: Path, entregas: Path, datos: Path, clave: str) -> None:
    while True:
        try:
            pedir("/iniciativas", clave)
            break
        except (OSError, urllib.error.URLError):
            time.sleep(0.5)
    bitacora = BitacoraSqlite(datos / "bitacora.sqlite")
    informes = Entregas(bitacora, entregas, partial(_cambio, datos))
    abierta = False
    while True:
        try:
            cargar(historias, clave)
            informes.actualizar()
        except Exception as error:  # Un archivo mal escrito no debe cerrar la sala.
            print(f"No pude actualizar los archivos: {type(error).__name__}", flush=True)
        if not abierta:
            abierta = webbrowser.open(f"{SALA}/#clave={clave}") or True
        time.sleep(3)


def main() -> None:
    opciones = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    opciones.add_argument("historias", type=Path)
    opciones.add_argument("--entregas", type=Path, default=RAIZ / ".datos" / "entregas")
    opciones.add_argument("--simulado", action="store_true")
    o = opciones.parse_args()
    if not o.historias.is_dir():
        raise SystemExit(f"No encuentro la carpeta {o.historias}")
    with socket.socket() as enchufe:
        if enchufe.connect_ex(("127.0.0.1", 8765)) == 0:
            raise SystemExit("La sala ya está abierta en otra ventana. Ciérrala primero.")
    if not (RAIZ / "src/plataforma/web/index.html").is_file():
        raise SystemExit("Falta compilar la sala: npm ci y npm run build en la carpeta sala.")
    if not o.simulado:
        revisar_sesion()
        if not shutil.which("docker"):
            raise SystemExit("Falta instalar Docker Desktop.")
        preparar_docker()
        os.environ["PLATAFORMA_EJECUTOR"] = "claude"
        os.environ.setdefault("PLATAFORMA_MODELO", MODELO)
    # Las tareas de ensayo y las reales no se mezclan.
    datos = RAIZ / ".datos" / ("simulado" if o.simulado else "real")
    os.environ["PLATAFORMA_DATOS"] = str(datos)
    clave = secrets.token_urlsafe(32)
    os.environ["PLATAFORMA_CLAVE"] = clave
    os.chdir(RAIZ)
    argumentos = (o.historias.resolve(), o.entregas.resolve(), datos, clave)
    threading.Thread(target=_acompanar, args=argumentos, daemon=True).start()
    print("Abro la sala. Deja esta ventana abierta mientras trabajan los agentes.", flush=True)
    plataforma.main()


if __name__ == "__main__":
    main()
