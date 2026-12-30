"""Órdenes que una persona puede dar.

Primero se guarda la decisión y después se avisa al orquestador. Si el proceso se cierra entre
ambos pasos, `continuar` retoma el trabajo sin volver a preguntar.
"""

from collections.abc import Callable
from datetime import UTC, datetime

from plataforma.dominio import Actor, Limites, Riesgo, Tarea

from .puertos import Bitacora, Conflicto, Orquestador


def ahora() -> datetime:
    return datetime.now(UTC)


def cambiar(bitacora: Bitacora, id: str, orden: Callable[[Tarea], Tarea]) -> Tarea:
    """Aplica una orden sobre la versión más reciente y la guarda."""
    for _ in range(5):
        antes = bitacora.leer(id)
        despues = orden(antes)
        if despues is antes:
            return antes
        try:
            bitacora.guardar(len(antes.eventos), despues)
            return despues
        except Conflicto:
            continue
    raise Conflicto("La tarea cambia demasiado rápido. Intenta de nuevo")


class Servicio:
    def __init__(self, bitacora: Bitacora, orquestador: Orquestador) -> None:
        self._bitacora = bitacora
        self._orquestador = orquestador

    def crear(
        self,
        id: str,
        historia: str,
        riesgo: Riesgo,
        *,
        actor: Actor,
        clave: str,
        limites: Limites | None = None,
    ) -> Tarea:
        tarea = Tarea.crear(
            id, historia, riesgo, actor=actor, clave=clave, momento=ahora(), limites=limites
        )
        self._bitacora.guardar_texto(historia)
        self._bitacora.guardar(0, tarea)
        return tarea

    def aprobar_historia(self, id: str, version: str, *, actor: Actor, clave: str) -> Tarea:
        return self._ordenar(
            id, lambda t: t.aprobar_historia(version, actor=actor, clave=clave, momento=ahora())
        )

    def aprobar_plan(self, id: str, version: str, *, actor: Actor, clave: str) -> Tarea:
        return self._ordenar(
            id, lambda t: t.aprobar_plan(version, actor=actor, clave=clave, momento=ahora())
        )

    def pedir_cambios(
        self, id: str, version: str, comentario: str, *, actor: Actor, clave: str
    ) -> Tarea:
        return self._ordenar(
            id,
            lambda t: t.pedir_cambios(
                version, comentario, actor=actor, clave=clave, momento=ahora()
            ),
        )

    def integrar(self, id: str, commit: str, *, actor: Actor, clave: str) -> Tarea:
        return self._ordenar(
            id, lambda t: t.integrar(commit, actor=actor, clave=clave, momento=ahora())
        )

    def reanudar(self, id: str, limites: Limites, *, actor: Actor, clave: str) -> Tarea:
        return self._ordenar(
            id, lambda t: t.reanudar(limites, actor=actor, clave=clave, momento=ahora())
        )

    def cancelar(self, id: str, motivo: str, *, actor: Actor, clave: str) -> Tarea:
        return self._ordenar(
            id, lambda t: t.cancelar(motivo, actor=actor, clave=clave, momento=ahora())
        )

    def continuar(self, id: str) -> Tarea:
        """Retoma una tarea después de un reinicio."""
        self._orquestador.avanzar(id)
        return self._bitacora.leer(id)

    def retomar(self) -> list[str]:
        """Al arrancar, continúa las tareas que se quedaron a medio trabajo."""
        activas = [i for i in self._bitacora.tareas() if self._bitacora.leer(i).trabajando]
        for id in activas:
            self._orquestador.avanzar(id)
        return activas

    def _ordenar(self, id: str, orden: Callable[[Tarea], Tarea]) -> Tarea:
        cambiar(self._bitacora, id, orden)
        return self.continuar(id)
