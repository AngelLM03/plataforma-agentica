"""Agente simulado: responde siempre igual, sin modelos ni costo real."""

import time
from decimal import Decimal

from plataforma.aplicacion.puertos import Consumo, Encargo, Entrega, Informe

_GASTO = Consumo(segundos=30, costo=Decimal("0.05"))


class EjecutorSimulado:
    """`fallos` es cuántas entregas no pasan las pruebas. `pausa` permite verlo trabajar."""

    def __init__(self, fallos: int = 0, consumo: Consumo = _GASTO, pausa: float = 0) -> None:
        self._fallos = fallos
        self._consumo = consumo
        self._pausa = pausa

    def _contar(self, encargo: Encargo, *pasos: str) -> None:
        for paso in pasos:
            encargo.avisar(paso)
            time.sleep(self._pausa)

    def planear(self, encargo: Encargo) -> Entrega:
        self._contar(encargo, "Lee la historia", "Busca riesgos", "Escribe el plan")
        nota = f"\nAtiende: {encargo.comentario}" if encargo.comentario else ""
        return Entrega(f"Plan para: {encargo.historia}{nota}", self._consumo, ("src/", "tests/"))

    def programar(self, encargo: Encargo) -> Entrega:
        self._contar(encargo, "Crea la rama", "Escribe las pruebas", "Escribe el código")
        return Entrega(
            f"simulado-{encargo.tarea}-{encargo.intento}", self._consumo, ("src/ejemplo.py",)
        )

    def probar(self, encargo: Encargo, commit: str) -> Informe:
        self._contar(encargo, "Prepara el entorno", "Ejecuta las pruebas")
        paso = encargo.intento > self._fallos
        return Informe(paso, "Pasan todas" if paso else "Falla 1 prueba", self._consumo)

    def revisar_seguridad(self, encargo: Encargo, commit: str) -> Informe:
        self._contar(encargo, "Busca secretos", "Revisa dependencias")
        return Informe(True, "Sin hallazgos", self._consumo)

    def revisar(self, encargo: Encargo, commit: str) -> Informe:
        self._contar(encargo, "Compara el cambio con el plan")
        return Informe(True, "Cumple el plan", self._consumo)
