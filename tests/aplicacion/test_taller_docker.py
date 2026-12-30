"""Prueba el aislamiento con un contenedor real. Necesita Docker y una imagen ya descargada."""

import os
import threading
import time
from collections.abc import Iterator

import pytest

from plataforma.adaptadores.repositorio_git import ENLACE, Archivo
from plataforma.adaptadores.taller_docker import TallerDocker, TallerRoto, limpiar

IMAGEN = os.environ.get("PLATAFORMA_IMAGEN_PRUEBA", "")
pytestmark = pytest.mark.skipif(not IMAGEN, reason="Define PLATAFORMA_IMAGEN_PRUEBA")

ARBOL = {
    "src/a.py": Archivo(b"a = 1\r\n"),
    "correr.sh": Archivo(b"#!/bin/sh\necho hola\n", "100755"),
    "src/con espacio ñ.txt": Archivo(b"x"),
    "atajo": Archivo(b"src/a.py", ENLACE),
}


@pytest.fixture
def taller() -> Iterator[TallerDocker]:
    with TallerDocker(IMAGEN, ARBOL) as t:
        yield t


def test_los_archivos_entran_y_salen_iguales(taller: TallerDocker) -> None:
    assert taller.arbol() == ARBOL
    assert taller.ejecutar("./correr.sh").salida == "hola\n"
    taller.escribir("tests/nueva/$(id).py", "ñ\n")
    assert taller.leer("tests/nueva/$(id).py").decode() == "ñ\n"
    assert taller.arbol()["tests/nueva/$(id).py"] == Archivo("ñ\n".encode())


@pytest.mark.parametrize(
    "intento",
    [
        "touch /usr/bin/x",
        "touch /etc/x",
        "chown 0:0 src/a.py",
        "mount -t tmpfs x /mnt",
        "mknod x b 8 0",
        "ls /sys/class/net | grep -v '^lo$'",
        "cat /var/run/docker.sock",
        "cat /etc/shadow",
        "unshare -r true",
    ],
)
def test_no_hay_como_salir(taller: TallerDocker, intento: str) -> None:
    assert taller.ejecutar(intento).codigo != 0


def test_no_hay_red_ni_privilegios(taller: TallerDocker) -> None:
    guion = (
        "import socket\n"
        "for d in (('1.1.1.1', 53), ('172.17.0.1', 80), ('169.254.169.254', 80)):\n"
        "    try: socket.create_connection(d, 2); print('ABIERTO', d)\n"
        "    except OSError: print('cerrado')\n"
    )
    taller.escribir("red.py", guion)
    assert taller.ejecutar("python3 red.py").salida.split() == ["cerrado"] * 3
    estado = taller.ejecutar("id -u; grep -E 'CapEff|NoNewPrivs' /proc/self/status").salida
    assert estado.split() == ["1000", "CapEff:", "0000000000000000", "NoNewPrivs:", "1"]


def test_no_llegan_variables_de_esta_computadora(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SECRETO_FICTICIO", "no-debe-verse")
    with TallerDocker(IMAGEN, {}) as t:
        assert "no-debe-verse" not in t.ejecutar("env; cat /proc/*/environ").salida


def test_un_comando_lento_o_ruidoso_no_detiene_la_plataforma(taller: TallerDocker) -> None:
    inicio = time.monotonic()
    assert taller.ejecutar("sleep 60", segundos=1).agotado
    assert time.monotonic() - inicio < 10
    ruido = taller.ejecutar("head -c 5000000 /dev/zero | tr '\\0' x; echo FIN")
    assert len(ruido.salida) < 50_000
    assert ruido.salida.endswith("FIN\n")


def test_llenar_disco_o_procesos_se_queda_dentro(taller: TallerDocker) -> None:
    lleno = taller.ejecutar("head -c 2000000000 /dev/zero > grande")
    assert lleno.codigo != 0
    taller.ejecutar("rm -f grande; i=0; while [ $i -lt 900 ]; do sleep 30 & i=$((i+1)); done", 5)
    assert taller.ejecutar("true").codigo in (0, 126, 128, 1, 255)


def test_un_archivo_especial_no_se_acepta(taller: TallerDocker) -> None:
    taller.ejecutar("mkfifo tubo")
    with pytest.raises(TallerRoto, match="especial"):
        taller.arbol()


def test_cerrar_interrumpe_lo_que_corre() -> None:
    t = TallerDocker(IMAGEN, {})
    threading.Timer(1, t.cerrar).start()
    inicio = time.monotonic()
    assert t.ejecutar("sleep 60").codigo != 0
    assert time.monotonic() - inicio < 15
    with pytest.raises(TallerRoto):
        t.leer("x")


def test_limpiar_borra_lo_que_quedo() -> None:
    t = TallerDocker(IMAGEN, {})
    limpiar()
    with pytest.raises(TallerRoto):
        t.leer("x")


@pytest.mark.parametrize("texto", ["x'; echo INYECTADO #", "$(echo INYECTADO)", "`id`", "'\"'"])
def test_sh_recibe_el_texto_sin_ejecutarlo(taller: TallerDocker, texto: str) -> None:
    pytest.importorskip("claude_agent_sdk")
    from plataforma.adaptadores.claude import _comillas

    assert taller.ejecutar(f"printf %s {_comillas(texto)}").salida == texto


def test_no_descarga_imagenes() -> None:
    with pytest.raises(TallerRoto):
        TallerDocker("imagen-que-no-existe:1", {})
