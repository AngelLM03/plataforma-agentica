"""Hace trabajar al orquestador sin detener a quien da la orden."""

import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Condition

from plataforma.aplicacion.puertos import Orquestador

_registro = logging.getLogger(__name__)


class EnSegundoPlano:
    """Una tarea nunca avanza dos veces a la vez. Si llega otra orden, da una vuelta más."""

    def __init__(self, orquestador: Orquestador, a_la_vez: int = 2) -> None:
        self._orquestador = orquestador
        self._hilos = ThreadPoolExecutor(a_la_vez, thread_name_prefix="tarea")
        self._cambio = Condition()
        self._activas: set[str] = set()
        self._pendientes: set[str] = set()

    def avanzar(self, id: str) -> None:
        with self._cambio:
            if id in self._activas:
                self._pendientes.add(id)
                return
            self._hilos.submit(self._correr, id)
            self._activas.add(id)

    def esperar(self, segundos: float = 10) -> bool:
        """Espera a que nadie trabaje. Devuelve False si se acaba el tiempo."""
        with self._cambio:
            return self._cambio.wait_for(lambda: not self._activas, segundos)

    def cerrar(self) -> None:
        self._hilos.shutdown(wait=True, cancel_futures=True)

    def _correr(self, id: str) -> None:
        while True:
            try:
                self._orquestador.avanzar(id)
            except Exception as error:
                _registro.error("La tarea %s se detuvo: %s", id, type(error).__name__)
            with self._cambio:
                if id in self._pendientes:
                    self._pendientes.remove(id)
                    continue
                self._activas.discard(id)
                self._cambio.notify_all()
                return
