"""Reglas de la plataforma. Solo usa la biblioteca estándar."""

from .modelo import Actor, Clase, Estado, Evento, Limites, Riesgo, Tipo, huella
from .tarea import ReglaIncumplida, Tarea

__all__ = [
    "Actor",
    "Clase",
    "Estado",
    "Evento",
    "Limites",
    "ReglaIncumplida",
    "Riesgo",
    "Tarea",
    "Tipo",
    "huella",
]
