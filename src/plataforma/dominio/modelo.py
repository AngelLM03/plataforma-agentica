"""Valores inmutables que comparten las reglas."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from hashlib import sha256
from types import MappingProxyType


class ReglaIncumplida(Exception):
    """La orden no se puede cumplir. Nada cambia."""


class Estado(StrEnum):
    LISTA = "lista"
    PLANEANDO = "planeando"
    PLAN_POR_APROBAR = "plan_por_aprobar"
    PROGRAMANDO = "programando"
    VERIFICANDO = "verificando"
    PR_POR_APROBAR = "pr_por_aprobar"
    INTEGRADA = "integrada"
    BLOQUEADA = "bloqueada"
    CANCELADA = "cancelada"


class Riesgo(StrEnum):
    BAJO = "bajo"
    MEDIO = "medio"
    ALTO = "alto"


class Clase(StrEnum):
    PERSONA = "persona"
    AGENTE = "agente"
    SISTEMA = "sistema"


class Tipo(StrEnum):
    CREADA = "creada"
    HISTORIA_APROBADA = "historia_aprobada"
    PLAN_ENTREGADO = "plan_entregado"
    PLAN_APROBADO = "plan_aprobado"
    CAMBIOS_PEDIDOS = "cambios_pedidos"
    CODIGO_ENTREGADO = "codigo_entregado"
    ENTREGA_RECHAZADA = "entrega_rechazada"
    VERIFICACION_REGISTRADA = "verificacion_registrada"
    CONSUMO_REGISTRADO = "consumo_registrado"
    BLOQUEADA = "bloqueada"
    REANUDADA = "reanudada"
    INTEGRADA = "integrada"
    CANCELADA = "cancelada"


@dataclass(frozen=True)
class Actor:
    """Quién actúa. La clase la asigna el sistema que autentica, nunca el propio actor."""

    clase: Clase
    id: str


@dataclass(frozen=True)
class Limites:
    fallos: int = 3
    segundos: int = 30 * 60
    costo: Decimal = Decimal("2.00")

    def __post_init__(self) -> None:
        if self.fallos < 1 or self.segundos <= 0 or not self.costo.is_finite() or self.costo <= 0:
            raise ValueError("Los límites deben ser mayores que cero")


@dataclass(frozen=True)
class Evento:
    """Un hecho ocurrido. La lista de eventos basta para reconstruir la tarea."""

    clave: str
    numero: int
    tipo: Tipo
    actor: Actor
    momento: datetime
    datos: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "datos", MappingProxyType(dict(self.datos)))


def huella(contenido: str) -> str:
    """Identifica un contenido exacto: si cambia un carácter, cambia la huella."""
    return sha256(contenido.encode()).hexdigest()
