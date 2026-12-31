"""La identidad de los agentes en GitHub: una GitHub App propia, sin claves personales.

La clave privada se queda en esta computadora y nunca entra a un contenedor. Con ella se piden
permisos que duran una hora y solo sirven para un repositorio.
"""

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jwt

API = "https://api.github.com"
PERMISOS = {"contents": "write", "pull_requests": "write"}

Pedir = Callable[[str, str, str, Any], Any]


class FalloGithub(Exception):
    """GitHub no aceptó una petición. El mensaje nunca incluye su respuesta."""

    def __init__(self, motivo: str, codigo: int = 0) -> None:
        super().__init__(motivo)
        self.codigo = codigo


def pedir(metodo: str, ruta: str, permiso: str, cuerpo: Any = None) -> Any:
    cabeceras = {"Accept": "application/vnd.github+json", "User-Agent": "plataforma-agentica"}
    if permiso:
        cabeceras["Authorization"] = f"Bearer {permiso}"
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    peticion = urllib.request.Request(f"{API}{ruta}", datos, cabeceras, method=metodo)
    try:
        with urllib.request.urlopen(peticion, timeout=30) as respuesta:
            return json.load(respuesta)
    except urllib.error.HTTPError as error:
        raise FalloGithub(f"GitHub respondió {error.code}", error.code) from None
    except (OSError, ValueError):
        raise FalloGithub("No se pudo hablar con GitHub") from None


@dataclass(frozen=True)
class Identidad:
    id: int
    slug: str
    clave: str

    def __repr__(self) -> str:
        return f"Identidad({self.slug})"  # La clave no debe aparecer en un error.


def archivo_identidad() -> Path:
    """En la carpeta del usuario: fuera del código y de las carpetas de trabajo."""
    base = os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share"
    return Path(base) / "plataforma-agentica" / "github.json"


def leer_identidad() -> Identidad | None:
    archivo = archivo_identidad()
    return Identidad(**json.loads(archivo.read_text("utf-8"))) if archivo.is_file() else None


class AppGithub:
    def __init__(self, identidad: Identidad, pedir: Pedir = pedir) -> None:
        self._identidad = identidad
        self._pedir = pedir

    def problemas(self, repos: Iterable[str]) -> list[str]:
        """Lo que falta o sobra para que la identidad solo alcance estos repositorios."""
        esperados = {r.lower(): r for r in repos}
        firma = self._firma()
        fallas, alcanzados = [], set()
        for i in self._pedir("GET", "/app/installations?per_page=100", firma, None):
            if i["repository_selection"] != "selected":
                fallas.append(f"En {i['account']['login']} puede entrar a todos los repositorios")
            if sobra := {k: v for k, v in i["permissions"].items() if not _permitido(k, v)}:
                fallas.append(f"Tiene permisos de más: {', '.join(sorted(sobra))}")
            permiso = self._permiso(i["id"], {"permissions": {"metadata": "read"}})
            ruta = "/installation/repositories?per_page=100"
            alcanzados |= {
                r["full_name"].lower()
                for r in self._pedir("GET", ruta, permiso, None)["repositories"]
            }
        fallas += [f"Falta darle acceso a {r}" for k, r in esperados.items() if k not in alcanzados]
        fallas += [f"Sobra el acceso a {r}" for r in sorted(alcanzados - esperados.keys())]
        return fallas

    def permiso(self, repo: str) -> str:
        """Un permiso de una hora para un solo repositorio."""
        i = self._pedir("GET", f"/repos/{repo}/installation", self._firma(), None)
        return self._permiso(
            i["id"], {"repositories": [repo.split("/")[1]], "permissions": PERMISOS}
        )

    def puede_integrar(self, repo: str) -> bool:
        """Falso si una regla de GitHub reserva los cambios de `main` a la persona."""
        reglas = self._pedir("GET", f"/repos/{repo}/rules/branches/main", self.permiso(repo), None)
        return not any(r["type"] == "update" for r in reglas)

    def _permiso(self, instalacion: int, alcance: dict[str, Any]) -> str:
        ruta = f"/app/installations/{instalacion}/access_tokens"
        return str(self._pedir("POST", ruta, self._firma(), alcance)["token"])

    def _firma(self) -> str:
        ahora = int(time.time())
        datos = {"iat": ahora - 60, "exp": ahora + 540, "iss": str(self._identidad.id)}
        return jwt.encode(datos, self._identidad.clave, algorithm="RS256")


def _permitido(nombre: str, nivel: str) -> bool:
    return nivel == PERMISOS.get(nombre) or (nombre, nivel) == ("metadata", "read")
