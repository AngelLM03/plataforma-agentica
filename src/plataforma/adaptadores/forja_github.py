"""Sube el commit aprobado y abre su PR con la identidad de los agentes."""

from collections.abc import Mapping
from subprocess import CalledProcessError, TimeoutExpired
from typing import Any
from urllib.parse import quote

from plataforma.aplicacion.puertos import NoPublicado

from .github_app import AppGithub, FalloGithub, Pedir, pedir
from .repositorio_git import RepositorioGit


class ForjaGithub:
    def __init__(
        self, repositorios: Mapping[str, RepositorioGit], app: AppGithub, pedir: Pedir = pedir
    ) -> None:
        self._repositorios = repositorios
        self._app = app
        self._pedir = pedir

    def abrir_pr(self, repo: str, codigo: str, commit: str, titulo: str, cuerpo: str) -> str:
        try:
            permiso = self._app.permiso(repo)
            rama = f"agente/{codigo}"
            # Un PR del mismo commit ya cumple, aunque alguien lo haya cerrado o integrado.
            filtro = f"head={quote(repo.split('/')[0])}:{quote(rama)}&state=all&per_page=100"
            previos = self._pedir("GET", f"/repos/{repo}/pulls?{filtro}", permiso, None)
            if igual := next((p for p in previos if p["head"]["sha"] == commit), None):
                return _direccion(igual)
            self._repositorios[repo].subir(rama, commit, permiso)
            abierto = next((p for p in previos if p["state"] == "open"), None)
            if abierto:  # Subir la rama ya lo actualizó.
                return _direccion(abierto)
            datos = {"title": titulo, "body": cuerpo, "head": rama, "base": "main"}
            nuevo = self._pedir("POST", f"/repos/{repo}/pulls", permiso, datos)
        except FalloGithub as error:
            raise NoPublicado(str(error)) from None
        except (CalledProcessError, TimeoutExpired):
            raise NoPublicado("GitHub no aceptó la rama con el código") from None
        if nuevo["head"]["sha"] != commit:
            raise NoPublicado("El PR no trae la versión que aprobaste. No lo integres")
        return _direccion(nuevo)


def _direccion(pr: Mapping[str, Any]) -> str:
    return str(pr["html_url"])
