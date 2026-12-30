"""Comprueba esta computadora sin gastar en modelos y deja un registro.

Uso: python herramientas/comprobar.py RUTA_DEL_REGISTRO
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).parents[1]
IMAGEN = "python:3.13-slim"
AISLADO = (
    *("docker", "run", "--rm", "--network=none", "--read-only", "--user=1000:1000"),
    *("--cap-drop=ALL", "--tmpfs=/tmp:rw,exec,size=1g"),
    *("--tmpfs=/trabajo:rw,exec,size=1g,uid=1000,gid=1000", "--workdir=/trabajo"),
    *("--env=HOME=/tmp", "taller-dotnet10", "sh", "-c"),
)
PYTEST = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]
PASOS: list[tuple[str, str, list[str]]] = [
    ("Docker responde", ".", ["docker", "version", "--format", "{{.Server.Version}}"]),
    ("Taller de .NET", ".", [*AISLADO, "dotnet new xunit -n Prueba && dotnet test Prueba"]),
    ("Paquetes de la sala", "sala", ["npm", "ci"]),
    ("Pruebas de la sala", "sala", ["npm", "test"]),
    ("Compilar la sala", "sala", ["npm", "run", "build"]),
    (
        "Herramientas de prueba",
        ".",
        [sys.executable, "-m", "pip", "install", "-q", "-e", ".", "--group", "dev"],
    ),
    ("Imagen de prueba", ".", ["docker", "pull", "-q", IMAGEN]),
    (
        "Pruebas de la plataforma",
        ".",
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
    ),
    ("Repositorio sin cambios", ".", ["git", "status", "--short", "--branch"]),
]


def main() -> int:
    registro = Path(sys.argv[1]).resolve()
    resumen = []
    with registro.open("w", encoding="utf-8") as archivo:
        for nombre, carpeta, orden in PASOS:
            print(f"{nombre}...", flush=True)
            archivo.write(f"\n===== {nombre}\n")
            archivo.flush()
            inicio = time.monotonic()
            programa = shutil.which(orden[0])  # En Windows, npm es npm.cmd.
            codigo = -1
            if programa:
                codigo = subprocess.run(
                    [programa, *orden[1:]],
                    cwd=RAIZ / carpeta,
                    stdin=subprocess.DEVNULL,
                    stdout=archivo,
                    stderr=subprocess.STDOUT,
                    env=os.environ | {"PLATAFORMA_IMAGEN_PRUEBA": IMAGEN, "PYTHONUTF8": "1"},
                    check=False,
                ).returncode
            estado = "BIEN " if codigo == 0 else "FALLA"
            linea = f"{estado} {nombre} ({time.monotonic() - inicio:.0f} s)"
            print(f"  {linea}", flush=True)
            resumen.append(linea)
        archivo.write("\n===== RESUMEN\n" + "\n".join(resumen) + "\n")
    return int(any(x.startswith("FALLA") for x in resumen))


if __name__ == "__main__":
    sys.exit(main())
