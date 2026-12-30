import ast
import sys
from pathlib import Path

DOMINIO = Path(__file__).parents[1] / "src" / "plataforma" / "dominio"


def test_el_dominio_solo_usa_la_biblioteca_estandar() -> None:
    archivos = list(DOMINIO.rglob("*.py"))
    assert archivos
    for archivo in archivos:
        for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
            if isinstance(nodo, ast.Import):
                modulos = [a.name for a in nodo.names]
            elif isinstance(nodo, ast.ImportFrom):
                assert nodo.level <= 1, f"{archivo.name} importa fuera del dominio"
                modulos = [nodo.module or ""] if nodo.level == 0 else []
            else:
                continue
            for modulo in modulos:
                raiz = modulo.split(".")[0]
                assert raiz in sys.stdlib_module_names, f"{archivo.name} importa {modulo}"
