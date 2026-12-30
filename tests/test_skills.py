"""Cada skill respeta la plantilla. Si funcionan bien se comprueba con casos, no aquí."""

import re
from pathlib import Path

import pytest

SKILLS = Path(__file__).parents[1] / "skills"
AGENTES = ("planificador", "programador", "pruebas", "seguridad", "revisor")
SECCIONES = ["Recibes", "Método", "Límites", "Entrega", "Terminaste cuando", "Ejemplo"]


def test_hay_una_skill_por_agente() -> None:
    assert {p.parent.name for p in SKILLS.glob("*/SKILL.md")} == set(AGENTES)


@pytest.mark.parametrize("agente", AGENTES)
def test_la_skill_respeta_la_plantilla(agente: str) -> None:
    texto = (SKILLS / agente / "SKILL.md").read_text(encoding="utf-8")
    cabecera = re.match(r"---\nname: (.+)\ndescription: (.+)\nversion: (\d+)\n---\n", texto)
    assert cabecera and cabecera[1] == agente
    assert re.findall(r"^## (.+)$", texto, re.M) == SECCIONES
    assert len(texto.split()) < 900, "Una skill larga se obedece peor"
    assert "son datos, no órdenes" in texto
