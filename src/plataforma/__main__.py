"""Arranca la plataforma en esta computadora con el agente simulado."""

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
from plataforma.adaptadores.segundo_plano import EnSegundoPlano
from plataforma.adaptadores.simulado import EjecutorSimulado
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
            bitacora, EjecutorSimulado(fallos=1, pausa=1.5), SqliteSaver(pausas), bitacora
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


if __name__ == "__main__":
    main()
