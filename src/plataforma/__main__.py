"""Arranca la plataforma en esta computadora.

Usa el agente simulado, salvo que `PLATAFORMA_EJECUTOR` sea `claude`.
"""

import os
import secrets
import sqlite3
from pathlib import Path

import uvicorn
from langgraph.checkpoint.sqlite import SqliteSaver

from plataforma.adaptadores.api import crear_api
from plataforma.adaptadores.bitacora_sqlite import BitacoraSqlite
from plataforma.adaptadores.grafo import OrquestadorLangGraph
from plataforma.adaptadores.iniciativas_toml import IniciativasToml
from plataforma.adaptadores.repositorio_git import RepositorioGit
from plataforma.adaptadores.segundo_plano import EnSegundoPlano
from plataforma.adaptadores.simulado import EjecutorSimulado
from plataforma.adaptadores.taller_docker import TallerDocker, TallerRoto, existe, limpiar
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
    fondo = EnSegundoPlano(
        OrquestadorLangGraph(
            bitacora, _ejecutor(iniciativas, carpeta), SqliteSaver(pausas), bitacora
        )
    )
    servicio = Servicio(bitacora, fondo, iniciativas)
    servicio.retomar()
    if "PLATAFORMA_CLAVE" not in os.environ:
        print(f"Abre la sala: http://127.0.0.1:8765/#clave={clave}", flush=True)
    try:
        # Una sala abierta mantiene su transmisión: sin este tope, el cierre esperaría para siempre.
        uvicorn.run(
            crear_api(servicio, bitacora, bitacora, iniciativas, clave),
            host="127.0.0.1",
            port=8765,
            timeout_graceful_shutdown=1,
        )
    finally:
        fondo.cerrar()
        pausas.close()


def _ejecutor(iniciativas: IniciativasToml, carpeta: Path) -> Ejecutor:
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
    repositorios = {
        r: RepositorioGit(
            carpeta / "repos" / f"{r.replace('/', '__')}.git", f"https://github.com/{r}"
        )
        for r in imagenes
    }
    return EjecutorClaude(
        repositorios,
        lambda repo, arbol: TallerDocker(imagenes[repo], arbol),
        Path("skills"),
        os.environ.get("PLATAFORMA_MODELO"),
    )


if __name__ == "__main__":
    main()
