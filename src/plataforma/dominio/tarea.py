"""Ciclo de vida de una tarea.

Cada orden valida las reglas y agrega eventos. El estado solo cambia en `_aplicar`, así que la
ejecución en vivo y la repetición de una ejecución pasada pasan por el mismo código.

Cada orden lleva una `clave` única. Repetir una orden con la misma clave no hace nada.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import Decimal

from .iniciativa import Iniciativa
from .modelo import (
    Actor,
    Clase,
    Estado,
    Evento,
    Limites,
    ReglaIncumplida,
    Riesgo,
    Tipo,
    huella,
)
from .plan import Plan, rechazo_de_cambio

TRABAJANDO = frozenset({Estado.PLANEANDO, Estado.PROGRAMANDO, Estado.VERIFICANDO})
CERRADA = frozenset({Estado.INTEGRADA, Estado.CANCELADA})
REGLAS = Actor(Clase.SISTEMA, "reglas")
PLANIFICADOR = "planificador"
PROGRAMADOR = "programador"


@dataclass(frozen=True)
class Tarea:
    """`iniciativa` y `repo` se fijan al crear: ningún evento posterior los cambia."""

    id: str = ""
    iniciativa: str = ""
    repo: str = ""
    estado: Estado = Estado.LISTA
    limites: Limites = field(default_factory=Limites)
    historia: str = ""
    plan: str | None = None
    archivos: tuple[str, ...] = ()
    commit: str | None = None
    fallos: int = 0
    segundos: int = 0
    costo: Decimal = Decimal(0)
    eventos: tuple[Evento, ...] = ()

    @property
    def codigo(self) -> str:
        """El identificador dentro de su iniciativa."""
        return self.id.removeprefix(f"{self.iniciativa}.")

    @property
    def trabajando(self) -> bool:
        """Indica si le toca a un agente y no a una persona."""
        return self.estado in TRABAJANDO

    # Creación y reconstrucción

    @classmethod
    def crear(
        cls,
        iniciativa: Iniciativa,
        codigo: str,
        historia: str,
        riesgo: Riesgo,
        *,
        actor: Actor,
        clave: str,
        momento: datetime,
        limites: Limites | None = None,
    ) -> "Tarea":
        if riesgo is Riesgo.ALTO:
            raise ReglaIncumplida("Una tarea de riesgo alto no se asigna a un agente")
        if not codigo.strip() or not historia.strip():
            raise ReglaIncumplida("La tarea necesita identificador e historia")
        tope = limites or Limites()
        datos = {
            "id": f"{iniciativa.id}.{codigo}",
            "iniciativa": iniciativa.id,
            "repo": iniciativa.repo,
            "historia": huella(historia),
            "riesgo": riesgo,
            **_escribir(tope),
        }
        return cls()._registrar(Tipo.CREADA, actor, clave, momento, datos)

    @classmethod
    def reconstruir(cls, eventos: Iterable[Evento]) -> "Tarea":
        tarea = cls()
        for evento in eventos:
            if evento.numero != len(tarea.eventos) + 1:
                raise ReglaIncumplida("Falta un evento o están en desorden")
            if (evento.tipo is Tipo.CREADA) != (evento.numero == 1):
                raise ReglaIncumplida("La historia debe empezar con la creación")
            tarea = tarea._aplicar(evento)
        if not tarea.eventos:
            raise ReglaIncumplida("No hay eventos para reconstruir la tarea")
        return tarea

    # Decisiones de una persona

    def aprobar_historia(
        self, historia: str, *, actor: Actor, clave: str, momento: datetime
    ) -> "Tarea":
        if self._repetida(clave, Tipo.HISTORIA_APROBADA, actor):
            return self
        self._exigir(actor, Clase.PERSONA, Estado.LISTA)
        self._misma_version(historia, self.historia, "La historia")
        return self._registrar(
            Tipo.HISTORIA_APROBADA, actor, clave, momento, {"historia": historia}
        )

    def aprobar_plan(self, plan: str, *, actor: Actor, clave: str, momento: datetime) -> "Tarea":
        if self._repetida(clave, Tipo.PLAN_APROBADO, actor):
            return self
        self._exigir(actor, Clase.PERSONA, Estado.PLAN_POR_APROBAR)
        self._misma_version(plan, self.plan, "El plan")
        return self._registrar(Tipo.PLAN_APROBADO, actor, clave, momento, {"plan": plan})

    def pedir_cambios(
        self, version: str, comentario: str, *, actor: Actor, clave: str, momento: datetime
    ) -> "Tarea":
        if self._repetida(clave, Tipo.CAMBIOS_PEDIDOS, actor):
            return self
        self._exigir(actor, Clase.PERSONA, Estado.PLAN_POR_APROBAR, Estado.PR_POR_APROBAR)
        en_plan = self.estado is Estado.PLAN_POR_APROBAR
        self._misma_version(version, self.plan if en_plan else self.commit, "Lo revisado")
        if not comentario.strip():
            raise ReglaIncumplida("Pedir cambios necesita un comentario")
        datos = {"version": version, "comentario": comentario.strip()}
        return self._registrar(Tipo.CAMBIOS_PEDIDOS, actor, clave, momento, datos)

    def integrar(self, commit: str, *, actor: Actor, clave: str, momento: datetime) -> "Tarea":
        if self._repetida(clave, Tipo.INTEGRADA, actor):
            return self
        self._exigir(actor, Clase.PERSONA, Estado.PR_POR_APROBAR)
        self._misma_version(commit, self.commit, "El commit")
        return self._registrar(Tipo.INTEGRADA, actor, clave, momento, {"commit": commit})

    def reanudar(self, limites: Limites, *, actor: Actor, clave: str, momento: datetime) -> "Tarea":
        """Vuelve a planear. Los límites son totales y deben dejar margen sobre lo consumido."""
        if self._repetida(clave, Tipo.REANUDADA, actor):
            return self
        self._exigir(actor, Clase.PERSONA, Estado.BLOQUEADA)
        if limites.costo <= self.costo or limites.segundos <= self.segundos:
            raise ReglaIncumplida("Los límites nuevos deben ser mayores que lo ya consumido")
        return self._registrar(Tipo.REANUDADA, actor, clave, momento, _escribir(limites))

    def cancelar(self, motivo: str, *, actor: Actor, clave: str, momento: datetime) -> "Tarea":
        if self._repetida(clave, Tipo.CANCELADA, actor):
            return self
        self._exigir(actor, Clase.PERSONA, *(set(Estado) - CERRADA))
        return self._registrar(Tipo.CANCELADA, actor, clave, momento, {"motivo": motivo.strip()})

    # Trabajo de agentes y del sistema

    # Lo que un agente entrega mal no es un error del sistema: queda registrado, cuenta como
    # fallo y le vuelve a tocar.

    def entregar_plan(self, plan: Plan, *, actor: Actor, clave: str, momento: datetime) -> "Tarea":
        if self._repetida(clave, Tipo.PLAN_ENTREGADO, actor):
            return self
        self._exigir(actor, Clase.AGENTE, Estado.PLANEANDO, solo=PLANIFICADOR)
        if detalle := plan.rechazo():
            return self._rechazar(detalle, actor, clave, momento)
        datos = {"plan": huella(plan.completo), "archivos": "\n".join(plan.archivos)}
        return self._registrar(Tipo.PLAN_ENTREGADO, actor, clave, momento, datos)

    def entregar_codigo(
        self,
        commit: str,
        archivos: tuple[str, ...],
        *,
        actor: Actor,
        clave: str,
        momento: datetime,
    ) -> "Tarea":
        """`archivos` son los que cambian respecto a `main`, calculados fuera del agente."""
        if self._repetida(clave, Tipo.CODIGO_ENTREGADO, actor):
            return self
        self._exigir(actor, Clase.AGENTE, Estado.PROGRAMANDO, solo=PROGRAMADOR)
        detalle = rechazo_de_cambio(archivos, self.archivos) if commit.strip() else "Falta commit"
        if detalle:
            return self._rechazar(detalle, actor, clave, momento)
        return self._registrar(Tipo.CODIGO_ENTREGADO, actor, clave, momento, {"commit": commit})

    def registrar_verificacion(
        self, commit: str, paso: bool, detalle: str, *, actor: Actor, clave: str, momento: datetime
    ) -> "Tarea":
        if self._repetida(clave, Tipo.VERIFICACION_REGISTRADA, actor):
            return self
        self._exigir(actor, Clase.SISTEMA, Estado.VERIFICANDO)
        self._misma_version(commit, self.commit, "El commit verificado")
        datos = {"commit": commit, "paso": "si" if paso else "no", "detalle": detalle}
        return self._registrar(Tipo.VERIFICACION_REGISTRADA, actor, clave, momento, datos)

    def registrar_consumo(
        self, segundos: int, costo: Decimal, *, actor: Actor, clave: str, momento: datetime
    ) -> "Tarea":
        """Suma lo gastado. Se acepta en cualquier estado: un gasto tardío también cuenta."""
        if self._repetida(clave, Tipo.CONSUMO_REGISTRADO, actor):
            return self
        self._exigir(actor, Clase.SISTEMA, *Estado)
        if segundos < 0 or not costo.is_finite() or costo < 0:
            raise ReglaIncumplida("El consumo no puede ser negativo")
        datos = {"segundos": str(segundos), "costo": str(costo)}
        return self._registrar(Tipo.CONSUMO_REGISTRADO, actor, clave, momento, datos)

    # Reglas internas

    def _repetida(self, clave: str, tipo: Tipo, actor: Actor) -> bool:
        previo = next((e for e in self.eventos if e.clave == clave), None)
        if previo is None:
            return False
        entrega = tipo in (Tipo.PLAN_ENTREGADO, Tipo.CODIGO_ENTREGADO)
        if entrega and previo.tipo is Tipo.ENTREGA_RECHAZADA and previo.actor == actor:
            return True
        if previo.tipo is not tipo or previo.actor != actor:
            raise ReglaIncumplida("Esa clave ya se usó para otra orden")
        return True

    def _rechazar(self, detalle: str, actor: Actor, clave: str, momento: datetime) -> "Tarea":
        datos = {"detalle": detalle}
        return self._registrar(Tipo.ENTREGA_RECHAZADA, actor, clave, momento, datos)

    def _exigir(self, actor: Actor, clase: Clase, *estados: Estado, solo: str = "") -> None:
        if actor.clase is not clase or (solo and actor.id != solo):
            raise ReglaIncumplida(f"Esta orden solo la puede dar: {solo or clase}")
        if self.estado not in estados:
            raise ReglaIncumplida(f"No se puede hacer en el estado: {self.estado}")

    @staticmethod
    def _misma_version(vista: str, actual: str | None, nombre: str) -> None:
        if vista != actual:
            raise ReglaIncumplida(f"{nombre} cambió. Revisa la versión actual")

    def _bloquear_si_excede(self, clave: str, momento: datetime) -> "Tarea":
        if self.estado not in TRABAJANDO:
            return self
        if self.costo >= self.limites.costo:
            motivo = "costo"
        elif self.segundos >= self.limites.segundos:
            motivo = "tiempo"
        elif self.fallos >= self.limites.fallos:
            motivo = "fallos"
        else:
            return self
        return self._aplicar(
            Evento(
                f"{clave}/bloqueo",
                len(self.eventos) + 1,
                Tipo.BLOQUEADA,
                REGLAS,
                momento,
                {"motivo": motivo},
            )
        )

    def _registrar(
        self, tipo: Tipo, actor: Actor, clave: str, momento: datetime, datos: dict[str, str]
    ) -> "Tarea":
        if not clave.strip() or not actor.id.strip():
            raise ReglaIncumplida("Falta la clave de la orden o la identidad del actor")
        if momento.tzinfo is None:
            raise ReglaIncumplida("El momento necesita zona horaria")
        evento = Evento(clave, len(self.eventos) + 1, tipo, actor, momento, datos)
        return self._aplicar(evento)._bloquear_si_excede(clave, momento)

    def _aplicar(self, e: Evento) -> "Tarea":
        t = replace(self, eventos=(*self.eventos, e))
        d = e.datos
        match e.tipo:
            case Tipo.CREADA:
                return replace(
                    t,
                    id=d["id"],
                    # Las tareas anteriores a las iniciativas no traen estos datos.
                    iniciativa=d.get("iniciativa", ""),
                    repo=d.get("repo", ""),
                    historia=d["historia"],
                    limites=_leer(d),
                )
            case Tipo.HISTORIA_APROBADA:
                return replace(t, estado=Estado.PLANEANDO)
            case Tipo.PLAN_ENTREGADO:
                archivos = tuple(filter(None, d.get("archivos", "").split("\n")))
                return replace(t, estado=Estado.PLAN_POR_APROBAR, plan=d["plan"], archivos=archivos)
            case Tipo.PLAN_APROBADO:
                return replace(t, estado=Estado.PROGRAMANDO)
            case Tipo.CAMBIOS_PEDIDOS:
                if t.estado is Estado.PLAN_POR_APROBAR:
                    return replace(t, estado=Estado.PLANEANDO, plan=None, archivos=())
                return replace(t, estado=Estado.PROGRAMANDO, commit=None)
            case Tipo.CODIGO_ENTREGADO:
                return replace(t, estado=Estado.VERIFICANDO, commit=d["commit"])
            case Tipo.ENTREGA_RECHAZADA:
                return replace(t, fallos=t.fallos + 1)
            case Tipo.VERIFICACION_REGISTRADA:
                if d["paso"] == "si":
                    return replace(t, estado=Estado.PR_POR_APROBAR)
                return replace(t, estado=Estado.PROGRAMANDO, commit=None, fallos=t.fallos + 1)
            case Tipo.CONSUMO_REGISTRADO:
                return replace(
                    t, segundos=t.segundos + int(d["segundos"]), costo=t.costo + Decimal(d["costo"])
                )
            case Tipo.BLOQUEADA:
                return replace(t, estado=Estado.BLOQUEADA)
            case Tipo.REANUDADA:
                return replace(
                    t,
                    estado=Estado.PLANEANDO,
                    limites=_leer(d),
                    plan=None,
                    archivos=(),
                    commit=None,
                    fallos=0,
                )
            case Tipo.INTEGRADA:
                return replace(t, estado=Estado.INTEGRADA)
            case Tipo.CANCELADA:
                return replace(t, estado=Estado.CANCELADA)


def _escribir(limites: Limites) -> dict[str, str]:
    return {
        "max_fallos": str(limites.fallos),
        "max_segundos": str(limites.segundos),
        "max_costo": str(limites.costo),
    }


def _leer(datos: Mapping[str, str]) -> Limites:
    return Limites(
        int(datos["max_fallos"]), int(datos["max_segundos"]), Decimal(datos["max_costo"])
    )
