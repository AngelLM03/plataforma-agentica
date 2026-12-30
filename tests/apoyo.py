"""Piezas que comparten las pruebas."""

from plataforma.aplicacion.puertos import NoExiste
from plataforma.dominio import Iniciativa

TIENDA = Iniciativa("tienda", "Tienda", "a/tienda")


class SoloTienda:
    def todas(self) -> list[Iniciativa]:
        return [TIENDA]

    def buscar(self, id: str) -> Iniciativa:
        if id != TIENDA.id:
            raise NoExiste(id)
        return TIENDA
