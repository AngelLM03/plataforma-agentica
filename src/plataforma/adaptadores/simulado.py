"""Agente simulado: responde siempre igual, sin modelos ni costo real."""

from decimal import Decimal

from plataforma.aplicacion.puertos import Consumo, Encargo, Entrega, Informe

_GASTO = Consumo(segundos=30, costo=Decimal("0.05"))


class EjecutorSimulado:
    """`fallos` indica cuántas entregas seguidas no pasan las pruebas."""

    def __init__(self, fallos: int = 0, consumo: Consumo = _GASTO) -> None:
        self._fallos = fallos
        self._consumo = consumo

    def planear(self, encargo: Encargo) -> Entrega:
        nota = f"\nAtiende: {encargo.comentario}" if encargo.comentario else ""
        return Entrega(f"Plan para: {encargo.historia}{nota}", self._consumo)

    def programar(self, encargo: Encargo) -> Entrega:
        return Entrega(f"simulado-{encargo.tarea}-{encargo.intento}", self._consumo)

    def probar(self, encargo: Encargo, commit: str) -> Informe:
        paso = encargo.intento > self._fallos
        return Informe(paso, "Pasan todas" if paso else "Falla 1 prueba", self._consumo)

    def revisar_seguridad(self, encargo: Encargo, commit: str) -> Informe:
        return Informe(True, "Sin hallazgos", self._consumo)

    def revisar(self, encargo: Encargo, commit: str) -> Informe:
        return Informe(True, "Cumple el plan", self._consumo)
