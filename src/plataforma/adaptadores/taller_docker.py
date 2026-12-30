"""Contenedor temporal donde se ejecuta lo que pide un agente.

No tiene red, claves ni carpetas de esta computadora. Los archivos entran y salen como un flujo
de datos, y todo se borra al cerrar.
"""

import io
import subprocess
import tarfile
import threading
from dataclasses import dataclass
from typing import IO, Self
from uuid import uuid4

from .repositorio_git import ENLACE, Arbol, Archivo

_CARPETA = "/trabajo"
_SALIDA = 20_000  # Lo que se conserva del principio y del final de una salida larga.
_MAX_BYTES = 500_000_000
_MAX_ARCHIVOS = 50_000
_AISLADO = (
    "--pull=never",
    "--network=none",
    "--read-only",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--user=1000:1000",
    "--ipc=private",
    "--init",
    "--memory=3g",
    "--memory-swap=3g",
    "--cpus=2",
    "--pids-limit=512",
    "--log-driver=none",
    "--tmpfs=/tmp:rw,exec,nosuid,nodev,size=1g,mode=1777",
    f"--tmpfs={_CARPETA}:rw,exec,nosuid,nodev,size=1g,uid=1000,gid=1000,mode=0700",
    f"--workdir={_CARPETA}",
    "--env=HOME=/tmp",
    "--label=plataforma.taller=1",
    "--entrypoint=sleep",
)


class TallerRoto(Exception):
    """El contenedor no está o no hizo lo que debía."""


@dataclass(frozen=True)
class Resultado:
    codigo: int
    salida: str
    agotado: bool = False


class TallerDocker:
    def __init__(self, imagen: str, arbol: Arbol) -> None:
        self._nombre = f"taller-{uuid4().hex}"
        try:
            _docker("run", "--detach", f"--name={self._nombre}", *_AISLADO, imagen, "infinity")
            self._dentro("tar", "-xf", "-", "-C", _CARPETA, entrada=_empacar(arbol))
        except BaseException:
            self.cerrar()
            raise

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.cerrar()

    def cerrar(self) -> None:
        """Detiene lo que esté corriendo y borra todo. Se puede llamar desde otro hilo."""
        subprocess.run(["docker", "rm", "--force", self._nombre], capture_output=True, check=False)

    def ejecutar(self, comando: str, segundos: int = 300) -> Resultado:
        """Corre un comando. Si tarda de más, se detiene."""
        orden = ["docker", "exec", self._nombre, "timeout", "--kill-after=5", str(segundos)]
        with subprocess.Popen(
            [*orden, "sh", "-c", comando],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as proceso:
            assert proceso.stdout
            # Un proceso que quede suelto puede dejar abierta la salida.
            guardia = threading.Timer(segundos + 15, proceso.kill)
            guardia.start()
            try:
                salida = _recortar(proceso.stdout)
                codigo = proceso.wait()
            finally:
                guardia.cancel()
        agotado = codigo in (124, 137) or codigo < 0
        return Resultado(codigo, salida, agotado)

    def leer(self, ruta: str) -> bytes:
        return self._dentro("head", "-c", "400000", "--", f"{_CARPETA}/{ruta}")

    def escribir(self, ruta: str, contenido: str) -> None:
        guion = 'mkdir -p -- "$(dirname -- "$1")" && cat > "$1"'
        destino = f"{_CARPETA}/{ruta}"
        self._dentro("sh", "-c", guion, "sh", destino, entrada=contenido.encode())

    def arbol(self) -> dict[str, Archivo]:
        """Los archivos como quedaron, sin escribirlos en esta computadora."""
        orden = ("tar", "-cf", "-", "--hard-dereference", "-C", _CARPETA, ".")
        with subprocess.Popen(
            ["docker", "exec", self._nombre, *orden],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        ) as proceso:
            assert proceso.stdout
            try:
                arbol = _desempacar(proceso.stdout)
            except tarfile.TarError as error:
                proceso.kill()
                raise TallerRoto("No se pudieron leer los archivos") from error
            except TallerRoto:
                proceso.kill()
                raise
        if proceso.returncode:
            raise TallerRoto(f"Leer los archivos terminó con código {proceso.returncode}")
        return arbol

    def _dentro(self, *orden: str, entrada: bytes = b"") -> bytes:
        return _docker("exec", "--interactive", self._nombre, *orden, entrada=entrada)


def existe(imagen: str) -> bool:
    return bool(_docker("images", "--quiet", imagen).strip())


def limpiar() -> None:
    """Borra talleres que quedaron de un cierre inesperado."""
    ids = _docker("ps", "--all", "--quiet", "--filter=label=plataforma.taller=1").split()
    if ids:
        _docker("rm", "--force", *(i.decode() for i in ids))


def _docker(*orden: str, entrada: bytes = b"") -> bytes:
    try:
        r = subprocess.run(
            ["docker", *orden], input=entrada, capture_output=True, timeout=120, check=False
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise TallerRoto("Docker no responde. Revisa que esté abierto") from error
    if r.returncode:
        raise TallerRoto(r.stderr.decode(errors="replace").strip()[-500:])
    return r.stdout


def _empacar(arbol: Arbol) -> bytes:
    memoria = io.BytesIO()
    with tarfile.open(fileobj=memoria, mode="w") as paquete:
        for ruta, archivo in arbol.items():
            m = tarfile.TarInfo(ruta)
            m.uid = m.gid = 1000
            if archivo.modo == ENLACE:
                m.type, m.linkname = tarfile.SYMTYPE, archivo.contenido.decode()
                paquete.addfile(m)
            else:
                m.size = len(archivo.contenido)
                m.mode = 0o755 if archivo.modo == "100755" else 0o644
                paquete.addfile(m, io.BytesIO(archivo.contenido))
    return memoria.getvalue()


def _desempacar(flujo: IO[bytes]) -> dict[str, Archivo]:
    arbol: dict[str, Archivo] = {}
    total = 0
    with tarfile.open(fileobj=flujo, mode="r|") as paquete:
        for m in paquete:
            total += m.size
            if total > _MAX_BYTES or len(arbol) >= _MAX_ARCHIVOS:
                raise TallerRoto("El trabajo ocupa demasiado")
            if m.isdir():
                continue
            ruta = m.name.removeprefix("./")
            if m.issym():
                arbol[ruta] = Archivo(m.linkname.encode(), ENLACE)
            elif m.isreg() and (datos := paquete.extractfile(m)):
                modo = "100755" if m.mode & 0o100 else "100644"
                arbol[ruta] = Archivo(datos.read(), modo)
            else:
                raise TallerRoto(f"Hay un archivo especial: {ruta!r}")
    while flujo.read(65536):  # tar rellena al final. Si no se lee, en Windows docker falla.
        pass
    return arbol


def _recortar(flujo: IO[bytes]) -> str:
    """Conserva el principio y el final, para que una salida enorme no llene la memoria."""
    inicio, final, total = b"", b"", 0
    while parte := flujo.read1(65536):  # type: ignore[attr-defined]
        total += len(parte)
        falta = _SALIDA - len(inicio)
        inicio += parte[:falta]
        final = (final + parte[max(falta, 0) :])[-_SALIDA:]
    if total > 2 * _SALIDA:
        medio = f"\n[se omiten {total - 2 * _SALIDA} bytes]\n".encode()
        return (inicio + medio + final).decode(errors="replace")
    return (inicio + final).decode(errors="replace")
