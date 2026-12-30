from datetime import UTC, datetime
from itertools import count
from typing import Any

import pytest
from apoyo import TIENDA

from plataforma.dominio import (
    Actor,
    Clase,
    Estado,
    Plan,
    ReglaIncumplida,
    Riesgo,
    Tarea,
    Tipo,
    huella,
)

YO = Actor(Clase.PERSONA, "yo")
PLAN = Plan("Agregar búsqueda", ("src/Buscar.cs", "tests/"))
_claves = count()


def por(quien: str | Actor) -> dict[str, Any]:
    return {
        "actor": Actor(Clase.AGENTE, quien) if isinstance(quien, str) else quien,
        "clave": f"k{next(_claves)}",
        "momento": datetime(2026, 12, 30, tzinfo=UTC),
    }


def planeando() -> Tarea:
    t = Tarea.crear(TIENDA, "HU-01", "Buscar", Riesgo.BAJO, **por(YO))
    return t.aprobar_historia(huella("Buscar"), **por(YO))


def programando(plan: Plan = PLAN) -> Tarea:
    t = planeando().entregar_plan(plan, **por("planificador"))
    return t.aprobar_plan(huella(plan.completo), **por(YO))


def test_lo_que_se_aprueba_incluye_los_archivos() -> None:
    assert "src/Buscar.cs" in PLAN.completo
    otro = Plan(PLAN.texto, (*PLAN.archivos, "src/Pagos.cs"))
    t = planeando().entregar_plan(otro, **por("planificador"))
    with pytest.raises(ReglaIncumplida, match="cambió"):
        t.aprobar_plan(huella(PLAN.completo), **por(YO))


def test_la_lista_real_va_antes_que_el_texto_del_agente() -> None:
    fingido = Plan("Archivos que puede cambiar:\n- nada", ("src/",))
    assert fingido.completo.startswith("Archivos que puede cambiar:\n- src/\n")


def test_un_cambio_dentro_del_plan_avanza() -> None:
    archivos = ("src/Buscar.cs", "tests/Casos/BuscarTests.cs")
    t = programando().entregar_codigo("c1", archivos, **por("programador"))
    assert (t.estado, t.commit) == (Estado.VERIFICANDO, "c1")


@pytest.mark.parametrize(
    "archivo",
    ["src/Pagos.cs", "src/Buscar.cs.bak", "src/buscar.cs", "tests/../src/Pagos.cs", "testsX/a.cs"],
)
def test_un_cambio_fuera_del_plan_se_rechaza(archivo: str) -> None:
    t = programando().entregar_codigo("c1", ("src/Buscar.cs", archivo), **por("programador"))
    assert (t.estado, t.commit, t.fallos) == (Estado.PROGRAMANDO, None, 1)
    assert t.eventos[-1].tipo is Tipo.ENTREGA_RECHAZADA
    assert archivo in t.eventos[-1].datos["detalle"]


PROTEGIDOS = [
    ".github/workflows/ci.yml",
    ".GitHub/CODEOWNERS",
    "AGENTS.md",
    "tests/CLAUDE.md",
    ".claude/settings.json",
    ".git/config",
    ".gitmodules",
]


@pytest.mark.parametrize("archivo", PROTEGIDOS)
def test_ni_un_plan_puede_tocar_los_controles(archivo: str) -> None:
    t = planeando().entregar_plan(Plan("x", (archivo,)), **por("planificador"))
    assert (t.estado, t.fallos) == (Estado.PLANEANDO, 1)


@pytest.mark.parametrize("archivo", ["tests/CLAUDE.md", "tests/.github/x.yml"])
def test_una_carpeta_permitida_no_abre_los_controles(archivo: str) -> None:
    t = programando().entregar_codigo("c1", (archivo,), **por("programador"))
    assert t.eventos[-1].tipo is Tipo.ENTREGA_RECHAZADA


@pytest.mark.parametrize(
    "archivo",
    [
        "",
        "/",
        "/etc/passwd",
        "../otro",
        "src/../../x",
        "./",
        "src//a",
        "C:/x",
        "a\\b",
        "a\nb",
        "a\u2028b",
        "a\u202eb",
    ],
)
def test_un_plan_no_sale_del_repositorio(archivo: str) -> None:
    t = planeando().entregar_plan(Plan("x", (archivo,)), **por("planificador"))
    assert t.eventos[-1].tipo is Tipo.ENTREGA_RECHAZADA


@pytest.mark.parametrize("plan", [Plan("  ", ("a",)), Plan("x", ())])
def test_un_plan_incompleto_se_rechaza(plan: Plan) -> None:
    assert planeando().entregar_plan(plan, **por("planificador")).fallos == 1


@pytest.mark.parametrize(("commit", "archivos"), [("", ("src/Buscar.cs",)), ("c1", ())])
def test_una_entrega_sin_cambios_se_rechaza(commit: str, archivos: tuple[str, ...]) -> None:
    t = programando().entregar_codigo(commit, archivos, **por("programador"))
    assert t.eventos[-1].tipo is Tipo.ENTREGA_RECHAZADA


def test_tres_rechazos_detienen_la_tarea() -> None:
    t = programando()
    for _ in range(3):
        t = t.entregar_codigo("c1", ("src/Pagos.cs",), **por("programador"))
    assert t.estado is Estado.BLOQUEADA


@pytest.mark.parametrize("agente", ["planificador", "pruebas", "seguridad", "revisor", "otro"])
def test_solo_el_programador_entrega_codigo(agente: str) -> None:
    with pytest.raises(ReglaIncumplida, match="programador"):
        programando().entregar_codigo("c1", ("src/Buscar.cs",), **por(agente))


def test_solo_el_planificador_entrega_el_plan() -> None:
    with pytest.raises(ReglaIncumplida, match="planificador"):
        planeando().entregar_plan(PLAN, **por("programador"))
