"""Piezas que comparten las pruebas."""

from pathlib import Path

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


def git(carpeta: Path) -> list[str]:
    """Git sin la identidad ni los saltos de línea que tenga configurados cada computadora."""
    ajustes = ("user.name=x", "user.email=x@x.invalid", "core.autocrlf=false")
    return ["git", "-C", str(carpeta), *(p for a in ajustes for p in ("-c", a))]
