"""Copia local de un repositorio. Aquí se calcula qué cambió un agente, sin preguntárselo.

Nada de lo que escribe un agente toca el disco de esta computadora: los archivos pasan de la
memoria a objetos de git. No hay carpeta de trabajo, y los hooks y la configuración del usuario
no se usan.
"""

import os
import subprocess
from base64 import b64encode
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha1
from pathlib import Path
from tempfile import TemporaryDirectory

ENLACE = "120000"
_AUTOR = "Agente Programador"


class CambioInvalido(Exception):
    """El cambio trae algo que git no debe guardar."""


@dataclass(frozen=True)
class Archivo:
    contenido: bytes
    modo: str = "100644"


Arbol = Mapping[str, Archivo]


class CambiosGit:
    def __init__(self, repositorios: "Mapping[str, RepositorioGit]") -> None:
        self._repositorios = repositorios

    def cambio(self, repo: str, codigo: str, commit: str) -> str:
        copia = self._repositorios[repo]
        return copia.diferencia(copia.base(codigo), commit)


class RepositorioGit:
    def __init__(self, carpeta: Path, origen: str) -> None:
        self._carpeta = carpeta
        self._origen = origen

    def actualizar(self) -> None:
        """Trae `main`. No usa credenciales: por ahora solo sirve para repositorios públicos."""
        if not (self._carpeta / "HEAD").exists():
            self._carpeta.mkdir(parents=True, exist_ok=True)
            self._git("init", "--bare", "--quiet")
        rama = "+refs/heads/main:refs/heads/main"
        self._git("fetch", "--quiet", "--no-tags", "--", self._origen, rama)

    def base(self, codigo: str) -> str:
        """El `main` del que partió la tarea. Se fija la primera vez."""
        ref = f"refs/plataforma/{codigo}/base"
        if not self._existe(ref):
            self._git("update-ref", ref, "refs/heads/main")
        return self._texto("rev-parse", ref)

    def ultima(self, codigo: str) -> str:
        """La última entrega de la tarea o, si no hay, su base."""
        rama = _rama(codigo)
        return self._texto("rev-parse", rama) if self._existe(rama) else self.base(codigo)

    def anterior(self, codigo: str, commit: str) -> str:
        """La entrega de la que partió `commit`, o nada si fue la primera."""
        base = self.base(codigo)
        antes = self._texto("rev-parse", f"{commit}^") if commit != base else base
        return "" if antes == base else antes

    def arbol(self, commit: str) -> dict[str, Archivo]:
        entradas: list[tuple[str, str, str]] = []
        for linea in self._git("ls-tree", "-r", "-z", commit).split(b"\0")[:-1]:
            datos, nombre = linea.split(b"\t", 1)
            modo, tipo, id = datos.decode().split()
            if tipo == "blob":  # Los submódulos no se descargan.
                entradas.append((nombre.decode(), modo, id))
        salida = self._git("cat-file", "--batch", entrada="".join(f"{e[2]}\n" for e in entradas))
        arbol: dict[str, Archivo] = {}
        inicio = 0
        for ruta, modo, _ in entradas:
            fin = salida.index(b"\n", inicio)
            largo = int(salida[inicio:fin].split()[2])
            arbol[ruta] = Archivo(salida[fin + 1 : fin + 1 + largo], modo)
            inicio = fin + 2 + largo
        return arbol

    def cambiados(self, desde: str, hasta: str) -> tuple[str, ...]:
        """Rutas agregadas, cambiadas o borradas. Mover un archivo cuenta como dos."""
        salida = self._git("diff-tree", "-r", "-z", "--name-only", "--no-renames", desde, hasta)
        return tuple(r.decode() for r in salida.split(b"\0")[:-1])

    def diferencia(self, desde: str, hasta: str) -> str:
        opciones = ("--no-ext-diff", "--no-textconv", "--no-renames")
        return self._git("diff", *opciones, desde, hasta).decode(errors="replace")

    def guardar(self, codigo: str, nuevo: Arbol, mensaje: str) -> str:
        """Crea el commit de una entrega en `agente/<codigo>` y devuelve su identificador."""
        antes_id = self.ultima(codigo)
        antes = self.arbol(antes_id)
        if malas := [r for r in nuevo if not _normal(r)]:
            raise CambioInvalido(f"Una ruta del cambio no es válida: {malas[0]!r}")
        ignorados = self._ignorados(codigo, [r for r in nuevo if r not in antes])
        esperados = {r for r in antes if r not in nuevo}
        lineas = [f"0 {'0' * 40}\t{r}" for r in sorted(esperados)]
        for ruta, archivo in nuevo.items():
            if ruta in ignorados or antes.get(ruta) == archivo:
                continue
            if archivo.modo == ENLACE:
                raise CambioInvalido(f"No se aceptan enlaces simbólicos: {ruta!r}")
            id = self._git("hash-object", "-w", "--stdin", entrada=archivo.contenido).decode()
            if id.strip() != _id(archivo.contenido):
                raise CambioInvalido(f"Git guardó otro contenido en {ruta!r}")
            lineas.append(f"{archivo.modo} {id.strip()}\t{ruta}")
            esperados.add(ruta)
        if not lineas:
            return antes_id
        with TemporaryDirectory() as temporal:
            indice = {"GIT_INDEX_FILE": str(Path(temporal) / "indice")}
            self._git("read-tree", antes_id, entorno=indice)
            try:
                registro = "".join(f"{x}\0" for x in lineas).encode()
                self._git("update-index", "-z", "--index-info", entrada=registro, entorno=indice)
            except subprocess.CalledProcessError as error:
                raise CambioInvalido("Una ruta del cambio no es válida") from error
            arbol = self._git("write-tree", entorno=indice).decode().strip()
        commit = self._texto("commit-tree", arbol, "-p", antes_id, "-m", mensaje)
        if (
            set(self.cambiados(antes_id, commit)) != esperados
        ):  # Git omite algunas rutas sin avisar.
            raise CambioInvalido("Git no guardó el cambio completo")
        self._git("update-ref", _rama(codigo), commit)
        return commit

    def subir(self, rama: str, commit: str, permiso: str) -> None:
        """Sube solo ese commit. Nunca fuerza la rama ni deja el permiso en la orden o en disco."""
        credencial = b64encode(f"x-access-token:{permiso}".encode()).decode()
        entorno = {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": f"http.{self._origen}.extraHeader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Basic {credencial}",
        }
        destino = f"{commit}:refs/heads/{rama}"
        self._git("push", "--quiet", "--", self._origen, destino, entorno=entorno)

    def _ignorados(self, codigo: str, rutas: list[str]) -> set[str]:
        """Usa las reglas de `main`, no las que el agente haya escrito."""
        if not rutas:
            return set()
        with TemporaryDirectory() as temporal:
            for ruta, archivo in self.arbol(self.base(codigo)).items():
                if ruta.split("/")[-1] == ".gitignore" and archivo.modo != ENLACE:
                    destino = Path(temporal, ruta)
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    destino.write_bytes(archivo.contenido)
            lista = "".join(f"{r}\0" for r in rutas)
            opciones = ("check-ignore", "--no-index", "-z", "--stdin")
            salida = self._git(
                *opciones, entrada=lista, trabajo=Path(temporal), aceptar=(0, 1), en=Path(temporal)
            )
        return {r.decode() for r in salida.split(b"\0")[:-1]}

    def _existe(self, ref: str) -> bool:
        return bool(self._git("for-each-ref", "--format=x", ref).strip())

    def _texto(self, *orden: str) -> str:
        return self._git(*orden).decode().strip()

    def _git(
        self,
        *orden: str,
        entrada: str | bytes = b"",
        entorno: Mapping[str, str] | None = None,
        trabajo: Path | None = None,
        en: Path | None = None,
        aceptar: tuple[int, ...] = (0,),
    ) -> bytes:
        comando = ["git", f"--git-dir={self._carpeta.resolve()}"]
        if trabajo:
            comando.append(f"--work-tree={trabajo}")
        comando += ["-c", f"core.hooksPath={os.devnull}", "-c", "core.fsmonitor=false"]
        comando += ["-c", "core.bare=false"] if trabajo else []
        limpio = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        limpio |= {
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_AUTHOR_NAME": _AUTOR,
            "GIT_AUTHOR_EMAIL": "agente@plataforma.invalid",
            "GIT_COMMITTER_NAME": "Plataforma",
            "GIT_COMMITTER_EMAIL": "plataforma@plataforma.invalid",
        }
        r = subprocess.run(
            [*comando, *orden],
            input=entrada.encode() if isinstance(entrada, str) else entrada,
            capture_output=True,
            env=limpio | dict(entorno or {}),
            cwd=en,
            timeout=300,
            check=False,
        )
        if r.returncode not in aceptar:
            raise subprocess.CalledProcessError(r.returncode, orden[0], r.stdout, r.stderr)
        return r.stdout


def _rama(codigo: str) -> str:
    return f"refs/heads/agente/{codigo}"


def _id(contenido: bytes) -> str:
    return sha1(b"blob %d\0" % len(contenido) + contenido, usedforsecurity=False).hexdigest()


def _normal(ruta: str) -> bool:
    partes = ruta.split("/")
    return ruta.isprintable() and all(p.lower() not in ("", ".", "..", ".git") for p in partes)
