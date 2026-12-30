"""Lo que la aplicación necesita del exterior."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from plataforma.dominio import Tarea


class Conflicto(Exception):
    """Otro proceso guardó antes. Hay que leer la tarea otra vez."""


class NoExiste(Exception):
    """No se encontró lo que se buscaba."""


@dataclass(frozen=True)
class Consumo:
    segundos: int
    costo: Decimal


@dataclass(frozen=True)
class Encargo:
    """Lo que recibe un agente. `intento` empieza en 1 y crece con cada entrega."""

    tarea: str
    historia: str
    plan: str
    comentario: str
    intento: int


@dataclass(frozen=True)
class Entrega:
    contenido: str
    consumo: Consumo


@dataclass(frozen=True)
class Informe:
    paso: bool
    detalle: str
    consumo: Consumo


class Ejecutor(Protocol):
    def planear(self, encargo: Encargo) -> Entrega: ...
    def programar(self, encargo: Encargo) -> Entrega: ...
    def probar(self, encargo: Encargo, commit: str) -> Informe: ...
    def revisar_seguridad(self, encargo: Encargo, commit: str) -> Informe: ...
    def revisar(self, encargo: Encargo, commit: str) -> Informe: ...


class Bitacora(Protocol):
    def leer(self, id: str) -> Tarea: ...
    def guardar(self, antes: int, tarea: Tarea) -> None:
        """Agrega los eventos posteriores a `antes`. Lanza Conflicto si ya no es el último."""

    def guardar_texto(self, texto: str) -> str:
        """Guarda el texto y devuelve su huella."""

    def leer_texto(self, huella: str) -> str: ...


class Orquestador(Protocol):
    def avanzar(self, id: str) -> None:
        """Trabaja hasta que la tarea termine o necesite a una persona."""
