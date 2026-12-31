"""Crea la identidad de los agentes en GitHub y comprueba su alcance.

Uso: python herramientas/conectar_github.py [INFORME.txt]

Abre el navegador. Tú das dos clics en GitHub: crear la identidad e instalarla en los repositorios
de iniciativas.toml. La clave se guarda en tu carpeta de usuario y no se muestra. Correrlo otra vez
solo comprueba lo que ya existe.
"""

import html
import json
import os
import secrets
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from plataforma.adaptadores.github_app import PERMISOS, AppGithub, FalloGithub, Identidad, pedir
from plataforma.adaptadores.iniciativas_toml import IniciativasToml

RAIZ = Path(__file__).parents[1]
PUERTO = 8766
AQUI = f"http://127.0.0.1:{PUERTO}"


def archivo_identidad() -> Path:
    """En la carpeta del usuario: fuera del código y de las carpetas de trabajo."""
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "plataforma-agentica" / "github.json"


def leer_identidad() -> Identidad | None:
    archivo = archivo_identidad()
    return Identidad(**json.loads(archivo.read_text("utf-8"))) if archivo.is_file() else None


def guardar_identidad(datos: dict[str, Any]) -> Identidad:
    identidad = Identidad(int(datos["id"]), str(datos["slug"]), str(datos["pem"]))
    archivo = archivo_identidad()
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.touch(mode=0o600)
    archivo.write_text(json.dumps(vars(identidad)), "utf-8")
    return identidad


def manifiesto(cuenta: str) -> dict[str, Any]:
    return {
        "name": f"agentes-{cuenta}".lower()[:34],
        "url": f"https://github.com/{cuenta}",
        "description": "Abre PR con el trabajo de los agentes. No integra ni despliega.",
        "redirect_url": f"{AQUI}/creada",
        "setup_url": f"{AQUI}/instalada",
        "public": False,
        "default_permissions": PERMISOS,
        "default_events": [],
    }


class Asistente:
    """Las tres páginas que acompañan los dos clics."""

    def __init__(self, repos: list[str], identidad: Identidad | None) -> None:
        self.repos = repos
        self.identidad = identidad
        self.estado = secrets.token_urlsafe(24)
        self.terminado = threading.Event()

    def pagina(self, direccion: str) -> tuple[int, str]:
        """Devuelve el código y el contenido, o la dirección a la que hay que ir si es 303."""
        partes = urlsplit(direccion)
        datos = {k: v[0] for k, v in parse_qs(partes.query).items()}
        if partes.path == "/":
            return (303, "/instalada") if self.identidad else (200, self._crear())
        if partes.path == "/creada" and not self.identidad:
            if not secrets.compare_digest(datos.get("state", ""), self.estado):
                return 403, "<h1>Esta página no viene del paso anterior</h1>"
            codigo = datos.get("code", "")
            if not codigo.isalnum():
                return 400, "<h1>GitHub no mandó el código esperado</h1>"
            respuesta = pedir("POST", f"/app-manifests/{codigo}/conversions", "")
            self.identidad = guardar_identidad(respuesta)
            return 303, self._instalar()
        if partes.path in ("/creada", "/instalada") and self.identidad:
            return 200, self._revisar()
        return 404, "<h1>No existe</h1>"

    def _instalar(self) -> str:
        assert self.identidad
        return f"https://github.com/apps/{self.identidad.slug}/installations/new"

    def _crear(self) -> str:
        cuenta = self.repos[0].split("/")[0]
        datos = html.escape(json.dumps(manifiesto(cuenta)))
        return f"""<h1>Una identidad para tus agentes</h1>
<p>Podrán subir una rama y abrir un PR en {_lista(self.repos)}. Nada más.</p>
<ol><li>Pulsa el botón y luego <b>Create GitHub App</b>.</li>
<li>En la pantalla siguiente elige <b>Only select repositories</b>, marca
{_lista(self.repos)} y pulsa <b>Install</b>.</li></ol>
<form method="post" action="https://github.com/settings/apps/new?state={self.estado}">
<input type="hidden" name="manifest" value="{datos}"><button>Ir a GitHub</button></form>"""

    def _revisar(self) -> str:
        assert self.identidad
        fallas = AppGithub(self.identidad).problemas(self.repos)
        if not fallas:
            self.terminado.set()
            return "<h1>Listo</h1><p>Ya puedes cerrar esta página y volver al chat.</p>"
        puntos = "".join(f"<li>{html.escape(f)}</li>" for f in fallas)
        return f"""<h1>Falta un paso</h1><ul>{puntos}</ul>
<p>Elige <b>Only select repositories</b> y marca solo {_lista(self.repos)}.</p>
<p><a href="{self._instalar()}">Corregir en GitHub</a></p>
<p><a href="/instalada">Ya lo hice, revisar otra vez</a></p>"""


def _lista(repos: list[str]) -> str:
    return ", ".join(f"<b>{html.escape(r)}</b>" for r in repos)


def _atender(asistente: Asistente) -> type[BaseHTTPRequestHandler]:
    class Manejador(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.headers.get("Host") != f"127.0.0.1:{PUERTO}":
                self.send_error(403)
                return
            try:
                codigo, texto = asistente.pagina(self.path)
            except FalloGithub as error:
                codigo, texto = 502, f"<h1>{html.escape(str(error))}</h1><p>Recarga la página.</p>"
            self.send_response(codigo)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            if codigo == 303:
                self.send_header("Location", texto)
                texto = ""
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            estilo = "body{font:18px/1.5 system-ui;max-width:40rem;margin:4rem auto;padding:0 1rem}"
            estilo += "button{font:inherit;padding:.6rem 1.2rem}li{margin:.5rem 0}"
            self.wfile.write(
                f'<!doctype html><html lang="es"><title>Conectar GitHub</title>'
                f"<style>{estilo}</style>{texto}".encode()
            )

        def log_message(self, format: str, *args: Any) -> None:
            """Sin registro: la dirección trae un código de un solo uso."""

    return Manejador


def main() -> None:
    repos = [i.repo for i in IniciativasToml(RAIZ / "iniciativas.toml").todas()]
    asistente = Asistente(repos, leer_identidad())
    try:
        listo = asistente.identidad and not AppGithub(asistente.identidad).problemas(repos)
    except FalloGithub as error:
        if error.codigo == 401:
            raise SystemExit(
                f"GitHub ya no reconoce la identidad. Borra {archivo_identidad()} y repite."
            ) from None
        raise SystemExit(str(error)) from None
    if not listo:
        servidor = ThreadingHTTPServer(("127.0.0.1", PUERTO), _atender(asistente))
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        print("Sigue los pasos en el navegador. Esta ventana espera hasta 30 minutos.", flush=True)
        webbrowser.open(AQUI)
        termino = asistente.terminado.wait(1800)
        servidor.shutdown()
        if not termino:
            raise SystemExit("No se completó. Puedes volver a intentarlo.")
    assert asistente.identidad
    app = AppGithub(asistente.identidad)
    lineas = [f"Identidad: {asistente.identidad.slug}[bot]"]
    for repo in repos:
        puede = "SI, falta la regla" if app.puede_integrar(repo) else "no"
        lineas.append(f"{repo}: puede abrir PR. Puede integrar en main: {puede}")
    print("\n".join(lineas))
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text("\n".join(lineas) + "\n", "utf-8")


if __name__ == "__main__":
    main()
