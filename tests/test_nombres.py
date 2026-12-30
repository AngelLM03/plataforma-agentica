"""Windows no distingue mayúsculas en los nombres ni acepta algunos de ellos."""

import re
import subprocess
from collections import Counter
from pathlib import Path

RAIZ = Path(__file__).parents[1]
RESERVADO = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?|.*[<>:\"|?*\\].*|.*[ .]", re.I)


def test_los_nombres_sirven_en_windows() -> None:
    orden = ["git", "-C", str(RAIZ), "ls-files", "-z", "--cached", "--others", "--exclude-standard"]
    salida = subprocess.run(orden, capture_output=True, check=True).stdout.decode()
    rutas = [r for r in salida.split("\0") if r and (RAIZ / r).exists()]
    # `./Sala` y `./sala` son el mismo módulo, aunque uno termine en .ts y otro en .tsx.
    modulos = Counter(str(Path(r).with_suffix("")).lower() for r in set(rutas) if _codigo(r))
    archivos = Counter(r.lower() for r in set(rutas))
    assert [r for r, n in (modulos | archivos).items() if n > 1] == []
    assert [r for r in rutas if any(RESERVADO.fullmatch(p) for p in r.split("/"))] == []


def _codigo(ruta: str) -> bool:
    return ruta.endswith((".ts", ".tsx"))
