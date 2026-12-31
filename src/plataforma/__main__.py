"""Arranca la plataforma en esta computadora.

Usa el agente simulado, salvo que `PLATAFORMA_EJECUTOR` sea `claude`.
"""

import os
import secrets
import sqlite3
from collections.abc import Mapping
from pathlib import Path

import uvicorn
from langgraph.checkpoint.sqlite import SqliteSaver

from plataforma.adaptadores.api import crear_api
from plataforma.adaptadores.bitacora_sqlite import BitacoraSqlite
from plataforma.adaptadores.grafo import OrquestadorLangGraph
from plataforma.adaptadores.iniciativas_toml import IniciativasToml
from plataforma.adaptadores.repositorio_git import CambiosGit, RepositorioGit
from plataforma.adaptadores.segundo_plano import EnSegundoPlano
from plataforma.adaptadores.simulado import EjecutorSimulado
from plataforma.adaptadores.taller_docker import TallerDocker, TallerRoto, existe, limpiar
from plataforma.aplicacion.entrega import Entregador
from plataforma.aplicacion.puertos import Ejecutor
from plataforma.aplicacion.servicio import Servicio
from plataforma.dominio import ReglaIncumplida


def main() -> None:
    lista = Path(os.environ.get("PLATAFORMA_INICIATIVAS", "iniciativas.toml"))
    try:
        iniciativas = IniciativasToml(lista)
    except (OSError, ValueError, ReglaIncumplida) as error:
        raise SystemExit(f"No se pudo leer {lista}: {error}") from error
    carpeta = Path(os.environ.get("PLATAFORMA_DATOS", ".datos"))
    carpeta.mkdir(parents=True, exist_ok=True)
    clave = os.environ.get("PLATAFORMA_CLAVE") or secrets.token_urlsafe(32)
    bitacora = BitacoraSqlite(carpeta / "bitacora.sqlite")
    pausas = sqlite3.connect(carpeta / "pausas.sqlite", check_same_thread=False)
    repositorios = {
        i.repo: RepositorioGit(
            carpeta / "repos" / f"{i.repo.replace('/', '__')}.git", f"https://github.com/{i.repo}"
        )
        for i in iniciativas.todas()
    }
    fondo = EnSegundoPlano(
        OrquestadorLangGraph(
            bitacora, _ejecutor(iniciativas, repositorios), SqliteSaver(pausas), bitacora
        )
    )
    servicio = Servicio(bitacora, fondo, iniciativas)
    entregador = _entregador(bitacora, repositorios)
    servicio.retomar()
    if "PLATAFORMA_CLAVE" not in os.environ:
        print(f"Abre la sala: http://127.0.0.1:8765/#clave={clave}", flush=True)
    try:
        # Una sala abierta mantiene su transmisión: sin este tope, el cierre esperaría para siempre.
        uvicorn.run(
            crear_api(servicio, bitacora, bitacora, iniciativas, clave, entregador=entregador),
            host="127.0.0.1",
            port=8765,
            timeout_graceful_shutdown=1,
        )
    finally:
        fondo.cerrar()
        pausas.close()


def _entregador(bitacora: BitacoraSqlite, repositorios: Mapping[str, RepositorioGit]) -> Entregador:
    """Con agentes simulados no hay código que mostrar ni publicar."""
    if os.environ.get("PLATAFORMA_EJECUTOR", "simulado") == "simulado":
        return Entregador(bitacora, bitacora)
    forja = None
    try:
        from plataforma.adaptadores.forja_github import ForjaGithub
        from plataforma.adaptadores.github_app import AppGithub, leer_identidad

        if identidad := leer_identidad():
            forja = ForjaGithub(repositorios, AppGithub(identidad))
    except ImportError:
        pass
    if not forja:
        print("Sin identidad en GitHub: aprobar un cambio no abrirá su PR.", flush=True)
    return Entregador(bitacora, bitacora, CambiosGit(repositorios), forja)


def _ejecutor(iniciativas: IniciativasToml, repositorios: Mapping[str, RepositorioGit]) -> Ejecutor:
    elegido = os.environ.get("PLATAFORMA_EJECUTOR", "simulado")
    if elegido == "simulado":
        return EjecutorSimulado(fallos=1, pausa=1.5)
    if elegido != "claude":
        raise SystemExit("PLATAFORMA_EJECUTOR debe ser simulado o claude")
    try:
        from plataforma.adaptadores.claude import EjecutorClaude
    except ImportError as error:
        raise SystemExit('Falta instalar: python -m pip install -e ".[claude]"') from error
    imagenes = {i.repo: i.imagen for i in iniciativas.todas()}
    if sin := [r for r, imagen in imagenes.items() if not imagen]:
        raise SystemExit(f"Falta la imagen de {', '.join(sin)} en la lista de iniciativas")
    try:
        limpiar()
        for repo, imagen in imagenes.items():
            if not existe(imagen):
                raise SystemExit(f"Falta construir la imagen {imagen} de {repo}. Ver talleres/")
    except TallerRoto as error:
        raise SystemExit(str(error)) from error
    return EjecutorClaude(
        repositorios,
        lambda repo, arbol: TallerDocker(imagenes[repo], arbol),
        Path("skills"),
        os.environ.get("PLATAFORMA_MODELO"),
    )


if __name__ == "__main__":
    main()
