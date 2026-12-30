from dataclasses import FrozenInstanceError, replace
from datetime import UTC, datetime
from decimal import Decimal
from itertools import count
from typing import Any

import pytest

from plataforma.dominio import (
    Actor,
    Clase,
    Estado,
    Iniciativa,
    Limites,
    Plan,
    ReglaIncumplida,
    Riesgo,
    Tarea,
    Tipo,
    huella,
)

PERSONA = Actor(Clase.PERSONA, "persona-1")
AGENTE = Actor(Clase.AGENTE, "programador")
PLANEA = Actor(Clase.AGENTE, "planificador")
SISTEMA = Actor(Clase.SISTEMA, "ci")
TIENDA = Iniciativa("tienda", "Tienda", "a/tienda")
HISTORIA = "Crear y consultar una tarea"
_claves = count()


def por(actor: Actor, clave: str | None = None) -> dict[str, Any]:
    return {
        "actor": actor,
        "clave": clave or f"orden-{next(_claves)}",
        "momento": datetime(2026, 12, 30, tzinfo=UTC),
    }


def plan(texto: str) -> Plan:
    return Plan(texto, ("src/",))


def visto(numero: int) -> str:
    return huella(plan(f"plan {numero}").completo)


def nueva(**extra: Any) -> Tarea:
    return Tarea.crear(TIENDA, "HU-01", HISTORIA, Riesgo.BAJO, **por(PERSONA), **extra)


def en(estado: Estado, **extra: Any) -> Tarea:
    """Lleva una tarea por el camino normal hasta el estado pedido."""
    t = nueva(**extra)
    pasos = [
        lambda t: t.aprobar_historia(huella(HISTORIA), **por(PERSONA)),
        lambda t: t.entregar_plan(plan("plan 1"), **por(PLANEA)),
        lambda t: t.aprobar_plan(visto(1), **por(PERSONA)),
        lambda t: t.entregar_codigo("c1", ("src/a.py",), **por(AGENTE)),
        lambda t: t.registrar_verificacion("c1", True, "", **por(SISTEMA)),
        lambda t: t.integrar("c1", **por(PERSONA)),
    ]
    for paso in pasos:
        if t.estado is estado:
            return t
        t = paso(t)
    assert t.estado is estado
    return t


def test_camino_completo() -> None:
    t = en(Estado.INTEGRADA)
    assert [e.tipo for e in t.eventos] == [
        Tipo.CREADA,
        Tipo.HISTORIA_APROBADA,
        Tipo.PLAN_ENTREGADO,
        Tipo.PLAN_APROBADO,
        Tipo.CODIGO_ENTREGADO,
        Tipo.VERIFICACION_REGISTRADA,
        Tipo.INTEGRADA,
    ]


def test_riesgo_alto_no_se_asigna() -> None:
    with pytest.raises(ReglaIncumplida, match="riesgo alto"):
        Tarea.crear(TIENDA, "X", HISTORIA, Riesgo.ALTO, **por(PERSONA))


@pytest.mark.parametrize("actor", [AGENTE, SISTEMA])
def test_solo_una_persona_decide(actor: Actor) -> None:
    ordenes = [
        lambda: en(Estado.LISTA).aprobar_historia(huella(HISTORIA), **por(actor)),
        lambda: en(Estado.PLAN_POR_APROBAR).aprobar_plan(visto(1), **por(actor)),
        lambda: en(Estado.PLAN_POR_APROBAR).pedir_cambios(visto(1), "no", **por(actor)),
        lambda: en(Estado.PR_POR_APROBAR).integrar("c1", **por(actor)),
        lambda: en(Estado.PROGRAMANDO).cancelar("", **por(actor)),
        lambda: bloqueada().reanudar(Limites(costo=Decimal(9)), **por(actor)),
    ]
    for orden in ordenes:
        with pytest.raises(ReglaIncumplida, match="persona"):
            orden()


def test_un_agente_no_verifica_su_trabajo() -> None:
    with pytest.raises(ReglaIncumplida, match="sistema"):
        en(Estado.VERIFICANDO).registrar_verificacion("c1", True, "", **por(AGENTE))


def test_la_aprobacion_vale_para_la_version_vista() -> None:
    t = en(Estado.PLAN_POR_APROBAR).pedir_cambios(visto(1), "Falta tope", **por(PERSONA))
    assert (t.estado, t.plan) == (Estado.PLANEANDO, None)
    t = t.entregar_plan(plan("plan 2"), **por(PLANEA))
    with pytest.raises(ReglaIncumplida, match="cambió"):
        t.aprobar_plan(visto(1), **por(PERSONA))
    assert t.aprobar_plan(visto(2), **por(PERSONA)).estado is Estado.PROGRAMANDO


def test_historia_y_commit_tambien_se_comparan() -> None:
    with pytest.raises(ReglaIncumplida, match="cambió"):
        nueva().aprobar_historia(huella("otra"), **por(PERSONA))
    with pytest.raises(ReglaIncumplida, match="cambió"):
        en(Estado.PR_POR_APROBAR).integrar("c2", **por(PERSONA))
    with pytest.raises(ReglaIncumplida, match="cambió"):
        en(Estado.VERIFICANDO).registrar_verificacion("c0", True, "", **por(SISTEMA))


def test_cambios_en_el_pr_obligan_a_verificar_otra_vez() -> None:
    t = en(Estado.PR_POR_APROBAR).pedir_cambios("c1", "Renombrar", **por(PERSONA))
    assert (t.estado, t.commit) == (Estado.PROGRAMANDO, None)
    assert t.entregar_codigo("c2", ("src/a.py",), **por(AGENTE)).estado is Estado.VERIFICANDO


def test_pedir_cambios_exige_comentario() -> None:
    with pytest.raises(ReglaIncumplida, match="comentario"):
        en(Estado.PLAN_POR_APROBAR).pedir_cambios(visto(1), "  ", **por(PERSONA))


def bloqueada() -> Tarea:
    return en(Estado.PROGRAMANDO).registrar_consumo(1, Decimal("2.00"), **por(SISTEMA))


def test_tres_fallos_bloquean() -> None:
    t = en(Estado.PROGRAMANDO)
    for i in range(3):
        assert t.estado is Estado.PROGRAMANDO
        t = t.entregar_codigo(f"c{i}", ("src/a.py",), **por(AGENTE))
        t = t.registrar_verificacion(f"c{i}", False, "falló", **por(SISTEMA))
    assert t.estado is Estado.BLOQUEADA
    assert t.eventos[-1].datos["motivo"] == "fallos"


@pytest.mark.parametrize(
    ("segundos", "costo", "motivo"), [(1800, "0", "tiempo"), (0, "2.00", "costo")]
)
def test_llegar_a_un_limite_bloquea(segundos: int, costo: str, motivo: str) -> None:
    casi = en(Estado.PROGRAMANDO).registrar_consumo(1799, Decimal("1.99"), **por(SISTEMA))
    assert casi.estado is Estado.PROGRAMANDO
    t = en(Estado.PROGRAMANDO).registrar_consumo(segundos, Decimal(costo), **por(SISTEMA))
    assert t.estado is Estado.BLOQUEADA
    assert t.eventos[-1].datos["motivo"] == motivo


def test_un_gasto_tardio_se_cuenta_y_frena_el_siguiente_trabajo() -> None:
    t = en(Estado.PLAN_POR_APROBAR).registrar_consumo(0, Decimal(5), **por(SISTEMA))
    assert t.estado is Estado.PLAN_POR_APROBAR
    t = t.aprobar_plan(visto(1), **por(PERSONA))
    assert t.estado is Estado.BLOQUEADA


def test_consumo_invalido() -> None:
    for segundos, costo in [(-1, "0"), (0, "-1"), (0, "NaN")]:
        with pytest.raises(ReglaIncumplida, match="negativo"):
            en(Estado.PROGRAMANDO).registrar_consumo(segundos, Decimal(costo), **por(SISTEMA))


def test_reanudar_exige_margen_y_un_plan_nuevo() -> None:
    t = bloqueada()
    with pytest.raises(ReglaIncumplida, match="mayores"):
        t.reanudar(Limites(), **por(PERSONA))
    with pytest.raises(ReglaIncumplida, match="mayores"):
        t.reanudar(Limites(costo=Decimal(4), segundos=1), **por(PERSONA))
    t = t.reanudar(Limites(costo=Decimal(4)), **por(PERSONA))
    assert (t.estado, t.plan, t.fallos, t.costo) == (Estado.PLANEANDO, None, 0, Decimal("2.00"))


def test_repetir_una_orden_no_hace_nada() -> None:
    t = en(Estado.PLAN_POR_APROBAR)
    orden = por(PERSONA, "aprobacion-1")
    una = t.aprobar_plan(visto(1), **orden)
    assert una.aprobar_plan(visto(1), **orden) is una
    consumo = por(SISTEMA, "consumo-1")
    gasto = una.registrar_consumo(5, Decimal("0.10"), **consumo)
    assert gasto.registrar_consumo(5, Decimal("0.10"), **consumo).costo == Decimal("0.10")


def test_una_clave_no_sirve_para_otra_orden() -> None:
    t = en(Estado.PLAN_POR_APROBAR).aprobar_plan(visto(1), **por(PERSONA, "k"))
    with pytest.raises(ReglaIncumplida, match="clave"):
        t.cancelar("", **por(PERSONA, "k"))
    otra = Actor(Clase.PERSONA, "persona-2")
    with pytest.raises(ReglaIncumplida, match="clave"):
        t.aprobar_plan(visto(1), **por(otra, "k"))


@pytest.mark.parametrize("estado", [e for e in Estado if e not in ("integrada", "cancelada")])
def test_se_puede_cancelar_lo_que_sigue_abierto(estado: Estado) -> None:
    t = bloqueada() if estado is Estado.BLOQUEADA else en(estado)
    t = t.cancelar("ya no hace falta", **por(PERSONA))
    assert t.estado is Estado.CANCELADA
    with pytest.raises(ReglaIncumplida, match="estado"):
        t.cancelar("", **por(PERSONA))


def test_no_se_saltan_pasos() -> None:
    with pytest.raises(ReglaIncumplida, match="estado"):
        nueva().entregar_plan(plan("plan"), **por(PLANEA))
    with pytest.raises(ReglaIncumplida, match="estado"):
        en(Estado.PLAN_POR_APROBAR).entregar_codigo("c1", ("src/a.py",), **por(AGENTE))
    with pytest.raises(ReglaIncumplida, match="estado"):
        en(Estado.PROGRAMANDO).integrar("c1", **por(PERSONA))


def test_reconstruir_da_la_misma_tarea() -> None:
    for t in (en(Estado.INTEGRADA), bloqueada(), nueva(limites=Limites(fallos=1))):
        assert Tarea.reconstruir(t.eventos) == t


def test_reconstruir_rechaza_una_historia_incompleta() -> None:
    eventos = en(Estado.PROGRAMANDO).eventos
    for malos in ((), eventos[1:], (*eventos[:1], *eventos[2:])):
        with pytest.raises(ReglaIncumplida):
            Tarea.reconstruir(malos)


def test_la_bitacora_no_se_puede_editar() -> None:
    evento = nueva().eventos[0]
    with pytest.raises(FrozenInstanceError):
        evento.numero = 9  # type: ignore[misc]
    with pytest.raises(TypeError):
        evento.datos["id"] = "otro"  # type: ignore[index]


def test_momento_necesita_zona_horaria() -> None:
    orden = por(PERSONA) | {"momento": datetime(2026, 1, 1)}
    with pytest.raises(ReglaIncumplida, match="zona horaria"):
        nueva().cancelar("", **orden)


@pytest.mark.parametrize("malos", [{"fallos": 0}, {"segundos": 0}, {"costo": Decimal(0)}])
def test_limites_invalidos(malos: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="mayores"):
        Limites(**malos)


def test_una_tarea_anterior_a_las_iniciativas_se_puede_leer() -> None:
    creada = nueva().eventos[0]
    datos = {k: v for k, v in creada.datos.items() if k not in ("iniciativa", "repo")}
    vieja = Tarea.reconstruir([replace(creada, datos=datos | {"id": "HU-01"})])
    assert (vieja.codigo, vieja.repo) == ("HU-01", "")
