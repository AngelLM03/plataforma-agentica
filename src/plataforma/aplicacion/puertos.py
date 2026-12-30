"""Lo que la aplicación necesita del exterior."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from plataforma.dominio import Iniciativa, Tarea


class Conflicto(Exception):
    """Otro proceso guardó antes. Hay que leer la tarea otra vez."""


class NoExiste(Exception):
    """No se encontró lo que se buscaba."""


@dataclass(frozen=True)
class Consumo:
    segundos: int
    costo: Decimal


def _callar(texto: str) -> None:
    """Descarta el aviso."""


@dataclass(frozen=True)
class Encargo:
    """Lo que recibe un agente. Solo puede escribir en `repo`.

    `comentario` es lo último que la persona pidió o la razón del último rechazo.
    `intento` empieza en 1 y crece con cada entrega. `avisar` cuenta en vivo qué está haciendo.
    """

    tarea: str
    repo: str
    historia: str
    plan: str
    comentario: str
    intento: int
    avisar: Callable[[str], None] = field(default=_callar, compare=False, repr=False)


@dataclass(frozen=True)
class Entrega:
    """`archivos` son los que el plan pide cambiar o los que el código cambió.

    En una entrega de código los calcula el adaptador con git, nunca los declara el agente.
    """

    contenido: str
    consumo: Consumo
    archivos: tuple[str, ...] = ()


@dataclass(frozen=True)
class Informe:
    paso: bool
    detalle: str
    consumo: Consumo


@dataclass(frozen=True)
class Publicado:
    """Un aviso para las pantallas. `numero` crece siempre y sirve para retomar la lectura."""

    numero: int
    tarea: str
    tipo: str
    momento: datetime
    datos: Mapping[str, str]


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

    def tareas(self) -> list[str]:
        """Identificadores de todas las tareas, de la más antigua a la más nueva."""


class Iniciativas(Protocol):
    def todas(self) -> list[Iniciativa]: ...
    def buscar(self, id: str) -> Iniciativa: ...


class Publicaciones(Protocol):
    def publicar(self, tarea: str, tipo: str, momento: datetime, datos: Mapping[str, str]) -> None:
        """Agrega un aviso de actividad. No cambia la tarea."""

    def desde(self, tarea: str, numero: int, maximo: int = 200) -> list[Publicado]:
        """Devuelve los avisos posteriores a `numero`, en orden."""


class Orquestador(Protocol):
    def avanzar(self, id: str) -> None:
        """Trabaja hasta que la tarea termine o necesite a una persona."""
