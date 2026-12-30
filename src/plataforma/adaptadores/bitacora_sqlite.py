"""Bitácora en SQLite. Los eventos solo se agregan: la base rechaza editarlos o borrarlos."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from plataforma.aplicacion.puertos import Conflicto, NoExiste
from plataforma.dominio import Actor, Clase, Evento, Tarea, Tipo, huella

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos (
    tarea TEXT NOT NULL, numero INTEGER NOT NULL, clave TEXT NOT NULL, tipo TEXT NOT NULL,
    clase TEXT NOT NULL, actor TEXT NOT NULL, momento TEXT NOT NULL, datos TEXT NOT NULL,
    PRIMARY KEY (tarea, numero), UNIQUE (tarea, clave)
);
CREATE TABLE IF NOT EXISTS textos (huella TEXT PRIMARY KEY, texto TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS no_editar BEFORE UPDATE ON eventos
BEGIN SELECT RAISE(ABORT, 'La bitácora no se edita'); END;
CREATE TRIGGER IF NOT EXISTS no_borrar BEFORE DELETE ON eventos
BEGIN SELECT RAISE(ABORT, 'La bitácora no se borra'); END;
"""


class BitacoraSqlite:
    def __init__(self, ruta: Path) -> None:
        self._ruta = ruta
        with self._abrir() as base:
            base.executescript(_ESQUEMA)

    @contextmanager
    def _abrir(self) -> Iterator[sqlite3.Connection]:
        base = sqlite3.connect(self._ruta, timeout=10)
        try:
            with base:
                yield base
        finally:
            base.close()

    def leer(self, id: str) -> Tarea:
        with self._abrir() as base:
            filas = base.execute(
                "SELECT clave, numero, tipo, clase, actor, momento, datos FROM eventos "
                "WHERE tarea = ? ORDER BY numero",
                (id,),
            ).fetchall()
        if not filas:
            raise NoExiste(f"No existe la tarea {id}")
        return Tarea.reconstruir(
            Evento(
                clave,
                numero,
                Tipo(tipo),
                Actor(Clase(clase), actor),
                datetime.fromisoformat(momento),
                json.loads(datos),
            )
            for clave, numero, tipo, clase, actor, momento, datos in filas
        )

    def guardar(self, antes: int, tarea: Tarea) -> None:
        filas = [
            (
                tarea.id,
                e.numero,
                e.clave,
                e.tipo,
                e.actor.clase,
                e.actor.id,
                e.momento.isoformat(),
                json.dumps(dict(e.datos), ensure_ascii=False),
            )
            for e in tarea.eventos[antes:]
        ]
        try:
            with self._abrir() as base:
                base.executemany("INSERT INTO eventos VALUES (?, ?, ?, ?, ?, ?, ?, ?)", filas)
        except sqlite3.IntegrityError as error:
            raise Conflicto(f"La tarea {tarea.id} ya cambió") from error

    def guardar_texto(self, texto: str) -> str:
        clave = huella(texto)
        with self._abrir() as base:
            base.execute("INSERT OR IGNORE INTO textos VALUES (?, ?)", (clave, texto))
        return clave

    def leer_texto(self, huella: str) -> str:
        with self._abrir() as base:
            fila = base.execute("SELECT texto FROM textos WHERE huella = ?", (huella,)).fetchone()
        if fila is None:
            raise NoExiste("No existe ese texto")
        return str(fila[0])
