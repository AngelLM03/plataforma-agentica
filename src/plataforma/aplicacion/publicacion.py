"""Traduce los eventos del dominio al contrato que leen las pantallas (docs/eventos.md)."""

from collections.abc import Iterator
from datetime import datetime

from plataforma.dominio import Tarea

VERSION = 1


def resumir(tarea: Tarea, antes: int) -> Iterator[tuple[str, datetime, dict[str, str]]]:
    """Un aviso por cada evento posterior a `antes`, con la tarea como quedó en ese punto."""
    for hasta in range(antes + 1, len(tarea.eventos) + 1):
        t = Tarea.reconstruir(tarea.eventos[:hasta])
        evento = t.eventos[-1]
        datos = {
            "estado": str(t.estado),
            "clase_actor": str(evento.actor.clase),
            "actor": evento.actor.id,
            "costo": str(t.costo),
            "segundos": str(t.segundos),
            "fallos": str(t.fallos),
            "plan": t.plan or "",
            "commit": t.commit or "",
        }
        for extra in ("comentario", "detalle", "motivo", "paso", "iniciativa", "repo"):
            if extra in evento.datos:
                datos[extra] = evento.datos[extra]
        yield f"tarea.{evento.tipo}", evento.momento, datos
