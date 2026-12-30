"""Órdenes que una persona puede dar.

Primero se guarda la decisión y después se avisa al orquestador. Si el proceso se cierra entre
ambos pasos, `continuar` retoma el trabajo sin volver a preguntar.
"""

from collections.abc import Callable
from datetime import UTC, datetime

from plataforma.dominio import Actor, Limites, ReglaIncumplida, Riesgo, Tarea

from .puertos import Bitacora, Conflicto, Iniciativas, NoExiste, Orquestador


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
    def __init__(
        self, bitacora: Bitacora, orquestador: Orquestador, iniciativas: Iniciativas
    ) -> None:
        self._iniciativas = iniciativas
        self._bitacora = bitacora
        self._orquestador = orquestador

    def crear(
        self,
        iniciativa: str,
        codigo: str,
        historia: str,
        riesgo: Riesgo,
        *,
        actor: Actor,
        clave: str,
        limites: Limites | None = None,
    ) -> Tarea:
        tarea = Tarea.crear(
            self._iniciativas.buscar(iniciativa),
            codigo,
            historia,
            riesgo,
            actor=actor,
            clave=clave,
            momento=ahora(),
            limites=limites,
        )
        self._bitacora.guardar_texto(historia)
        try:
            self._bitacora.guardar(0, tarea)
        except Conflicto as error:
            raise Conflicto(f"Ya existe la tarea {codigo} en {iniciativa}") from error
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
        """Siempre se puede, aunque el repositorio ya no esté permitido."""
        cambiar(
            self._bitacora,
            id,
            lambda t: t.cancelar(motivo, actor=actor, clave=clave, momento=ahora()),
        )
        self._orquestador.avanzar(id)
        return self._bitacora.leer(id)

    def continuar(self, id: str) -> Tarea:
        """Retoma una tarea después de un reinicio."""
        self._exigir_permiso(self._bitacora.leer(id))
        self._orquestador.avanzar(id)
        return self._bitacora.leer(id)

    def retomar(self) -> list[str]:
        """Al arrancar, continúa las tareas que se quedaron a medio trabajo."""
        tareas = [self._bitacora.leer(i) for i in self._bitacora.tareas()]
        activas = [t.id for t in tareas if t.trabajando and self._permitida(t)]
        for id in activas:
            self._orquestador.avanzar(id)
        return activas

    def _ordenar(self, id: str, orden: Callable[[Tarea], Tarea]) -> Tarea:
        def revisar(t: Tarea) -> Tarea:
            self._exigir_permiso(t)
            return orden(t)

        cambiar(self._bitacora, id, revisar)
        return self.continuar(id)

    def _permitida(self, t: Tarea) -> bool:
        try:
            return self._iniciativas.buscar(t.iniciativa).repo == t.repo
        except NoExiste:
            return False

    def _exigir_permiso(self, t: Tarea) -> None:
        if not self._permitida(t):
            repo = t.repo or "un repositorio sin definir"
            raise ReglaIncumplida(
                f"Los agentes no pueden trabajar en {repo}. Revisa la lista de iniciativas"
            )
