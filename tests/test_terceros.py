"""El repositorio es público: nadie de fuera debe activar agentes ni alcanzar claves."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

RAIZ = Path(__file__).parents[1]
FLUJOS = sorted((RAIZ / ".github" / "workflows").glob("*.y*ml"))


def problemas(texto: str) -> list[str]:
    """Lo que dejaría a una cuenta ajena obtener permisos o claves desde un flujo."""
    flujo: dict[Any, Any] = yaml.safe_load(texto)
    # YAML lee la palabra `on` como verdadero.
    eventos = flujo.get("on", flujo.get(True))
    nombres = {eventos} if isinstance(eventos, str) else set(eventos)
    fallas = [f"evento {e}" for e in sorted(nombres - {"pull_request", "push"})]
    if flujo.get("permissions") != {"contents": "read"}:
        fallas.append("permisos generales")
    for nombre, trabajo in flujo["jobs"].items():
        if "permissions" in trabajo:
            fallas.append(f"permisos de {nombre}")
        if not str(trabajo.get("runs-on", "")).startswith("ubuntu-"):
            fallas.append(f"equipo de {nombre}")
        for paso in trabajo.get("steps", []):
            usa = paso.get("uses", "")
            if usa and not re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", usa):
                fallas.append(f"acción sin fijar {usa}")
            guarda = (paso.get("with") or {}).get("persist-credentials") is not False
            if usa.startswith("actions/checkout@") and guarda:
                fallas.append(f"credencial guardada en {nombre}")
            # El título de un PR ajeno puede traer comandos.
            if "${{" in paso.get("run", ""):
                fallas.append(f"dato externo en una orden de {nombre}")
    if re.search(r"\bsecrets\b", texto):
        fallas.append("usa secretos")
    return fallas


@pytest.mark.parametrize("flujo", FLUJOS, ids=lambda f: f.name)
def test_ningun_flujo_da_permisos_a_terceros(flujo: Path) -> None:
    assert problemas(flujo.read_text("utf-8")) == []


def test_hay_flujos_que_revisar() -> None:
    assert FLUJOS


@pytest.mark.parametrize(
    ("antes", "despues", "falla"),
    [
        ("  pull_request:", "  pull_request_target:", "evento pull_request_target"),
        ("  pull_request:", "  pull_request:\n  issues:", "evento issues"),
        ("  pull_request:", "  pull_request:\n  issue_comment:", "evento issue_comment"),
        ("contents: read", "contents: write", "permisos generales"),
        ("runs-on: ubuntu-latest", "runs-on: self-hosted", "equipo de"),
        ("persist-credentials: false", "persist-credentials: true", "credencial guardada"),
        ("ruff check .", "echo ${{ github.event.pull_request.title }}", "dato externo"),
        ("ruff check .", "echo $X # secrets.CLAVE", "usa secretos"),
        (r"@[0-9a-f]{40}", "@v7", "acción sin fijar"),
    ],
)
def test_se_nota_un_flujo_peligroso(antes: str, despues: str, falla: str) -> None:
    texto = (RAIZ / ".github/workflows/ci.yml").read_text("utf-8")
    cambiado = re.sub(antes, lambda _: despues, texto)
    assert cambiado != texto
    assert falla in " ".join(problemas(cambiado))
