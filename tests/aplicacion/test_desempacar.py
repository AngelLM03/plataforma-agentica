"""Leer lo que sale del contenedor, sin Docker."""

import io
import tarfile

import pytest

from plataforma.adaptadores.repositorio_git import Archivo
from plataforma.adaptadores.taller_docker import TallerRoto, _desempacar, _empacar


@pytest.mark.parametrize("bloques", range(21))
def test_se_lee_hasta_el_final(bloques: int) -> None:
    """Si queda algo sin leer, en Windows quien escribe falla y el trabajo se pierde."""
    arbol = {"a": Archivo(b"x" * 512 * bloques)}
    flujo = io.BytesIO(_empacar(arbol))
    assert _desempacar(flujo) == arbol
    assert flujo.read() == b""


def test_un_paquete_cortado_no_se_acepta() -> None:
    with pytest.raises((TallerRoto, tarfile.TarError)):
        _desempacar(io.BytesIO(_empacar({"a": Archivo(b"x" * 5000)})[:2000]))
