import sqlite3
import threading
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest
from apoyo import SoloTienda
from langgraph.checkpoint.sqlite import SqliteSaver

from plataforma.adaptadores.bitacora_sqlite import BitacoraSqlite
from plataforma.adaptadores.grafo import OrquestadorLangGraph
from plataforma.adaptadores.simulado import EjecutorSimulado
from plataforma.aplicacion.puertos import (
    Conflicto,
    Consumo,
    Encargo,
    Entrega,
    Informe,
    NoExiste,
    NoTermino,
)
from plataforma.aplicacion.servicio import Servicio
from plataforma.dominio import (
    Actor,
    Clase,
    Estado,
    Limites,
    ReglaIncumplida,
    Riesgo,
    Tarea,
    Tipo,
    huella,
)

YO = Actor(Clase.PERSONA, "persona-1")
HISTORIA = "Crear y consultar una tarea"


class Sistema:
    """Todo conectado sobre una carpeta. Crear otro con la misma carpeta simula un reinicio."""

    def __init__(self, carpeta: Path, ejecutor: EjecutorSimulado | None = None) -> None:
        self.bitacora = BitacoraSqlite(carpeta / "bitacora.sqlite")
        base = sqlite3.connect(carpeta / "pausas.sqlite", check_same_thread=False)
        self.grafo = OrquestadorLangGraph(
            self.bitacora, ejecutor or EjecutorSimulado(), SqliteSaver(base), self.bitacora
        )
        self.servicio = Servicio(self.bitacora, self.grafo, SoloTienda())

    def hasta_plan(self, limites: Limites | None = None) -> Tarea:
        self.servicio.crear(
            "tienda", "T", HISTORIA, Riesgo.BAJO, actor=YO, clave="crear", limites=limites
        )
        return self.servicio.aprobar_historia(
            "tienda.T", huella(HISTORIA), actor=YO, clave="historia"
        )

    def aprobar_plan(self, t: Tarea, clave: str = "plan") -> Tarea:
        assert t.plan
        return self.servicio.aprobar_plan("tienda.T", t.plan, actor=YO, clave=clave)


def test_de_la_historia_a_la_integracion(tmp_path: Path) -> None:
    s = Sistema(tmp_path)
    t = s.hasta_plan()
    assert t.estado is Estado.PLAN_POR_APROBAR
    t = s.aprobar_plan(t)
    assert (t.estado, t.fallos) == (Estado.PR_POR_APROBAR, 0)
    assert t.costo == Decimal("0.25")  # Cinco agentes, 0.05 cada uno.
    assert t.commit
    t = s.servicio.integrar("tienda.T", t.commit, actor=YO, clave="integrar")
    assert t.estado is Estado.INTEGRADA


def test_si_fallan_las_pruebas_el_programador_reintenta(tmp_path: Path) -> None:
    s = Sistema(tmp_path, EjecutorSimulado(fallos=2))
    t = s.aprobar_plan(s.hasta_plan())
    assert (t.estado, t.fallos, t.commit) == (Estado.PR_POR_APROBAR, 2, "simulado-T-3")


def test_tres_fallos_detienen_y_una_persona_reanuda(tmp_path: Path) -> None:
    s = Sistema(tmp_path, EjecutorSimulado(fallos=3))
    t = s.aprobar_plan(s.hasta_plan())
    assert t.estado is Estado.BLOQUEADA
    t = s.servicio.reanudar("tienda.T", Limites(costo=Decimal(5)), actor=YO, clave="reanudar")
    assert t.estado is Estado.PLAN_POR_APROBAR
    assert s.aprobar_plan(t, "plan-2").estado is Estado.PR_POR_APROBAR


def test_las_pausas_sobreviven_a_un_reinicio(tmp_path: Path) -> None:
    t = Sistema(tmp_path).hasta_plan()
    assert Sistema(tmp_path).aprobar_plan(t).estado is Estado.PR_POR_APROBAR


def test_el_comentario_llega_al_planificador(tmp_path: Path) -> None:
    s = Sistema(tmp_path)
    t = s.hasta_plan()
    assert t.plan
    nuevo = s.servicio.pedir_cambios(
        "tienda.T", t.plan, "Agrega un tope", actor=YO, clave="cambios"
    )
    assert nuevo.estado is Estado.PLAN_POR_APROBAR
    assert nuevo.plan and nuevo.plan != t.plan
    assert "Agrega un tope" in s.bitacora.leer_texto(nuevo.plan)
    with pytest.raises(ReglaIncumplida, match="cambió"):
        s.aprobar_plan(t)


def test_repetir_una_aprobacion_no_repite_trabajo(tmp_path: Path) -> None:
    s = Sistema(tmp_path)
    t = s.hasta_plan()
    una = s.aprobar_plan(t)
    assert s.aprobar_plan(t) == una


def test_el_gasto_detiene_antes_de_pedir_aprobacion(tmp_path: Path) -> None:
    caro = EjecutorSimulado(consumo=Consumo(1, Decimal(3)))
    t = Sistema(tmp_path, caro).hasta_plan()
    assert (t.estado, t.plan) == (Estado.BLOQUEADA, None)


def test_un_hallazgo_de_seguridad_impide_avanzar(tmp_path: Path) -> None:
    class Inseguro(EjecutorSimulado):
        def revisar_seguridad(self, encargo: Encargo, commit: str) -> Informe:
            return Informe(False, "Secreto en el código", self._consumo)

        def revisar(self, encargo: Encargo, commit: str) -> Informe:
            raise AssertionError("El revisor no debe trabajar si seguridad falló")

    s = Sistema(tmp_path, Inseguro())
    t = s.aprobar_plan(s.hasta_plan())
    assert t.estado is Estado.BLOQUEADA
    verificadas = [e for e in t.eventos if e.tipo is Tipo.VERIFICACION_REGISTRADA]
    assert "Secreto en el código" in verificadas[0].datos["detalle"]


def test_pruebas_y_seguridad_corren_a_la_vez(tmp_path: Path) -> None:
    encuentro = threading.Barrier(2, timeout=5)

    class Paralelo(EjecutorSimulado):
        def probar(self, encargo: Encargo, commit: str) -> Informe:
            encuentro.wait()
            return super().probar(encargo, commit)

        def revisar_seguridad(self, encargo: Encargo, commit: str) -> Informe:
            encuentro.wait()
            return super().revisar_seguridad(encargo, commit)

    s = Sistema(tmp_path, Paralelo())
    assert s.aprobar_plan(s.hasta_plan()).estado is Estado.PR_POR_APROBAR


def test_cancelar_descarta_el_trabajo_en_curso(tmp_path: Path) -> None:
    bitacora = BitacoraSqlite(tmp_path / "bitacora.sqlite")

    class Cancelado(EjecutorSimulado):
        def programar(self, encargo: Encargo) -> Entrega:
            t = bitacora.leer("tienda.T")
            fin = t.cancelar("alto", actor=YO, clave="alto", momento=t.eventos[-1].momento)
            bitacora.guardar(len(t.eventos), fin)
            return super().programar(encargo)

    s = Sistema(tmp_path, Cancelado())
    t = s.aprobar_plan(s.hasta_plan())
    assert (t.estado, t.commit) == (Estado.CANCELADA, None)
    assert t.costo == Decimal("0.10")  # El trabajo descartado también se cobra.


def test_un_cierre_a_medio_paso_se_retoma(tmp_path: Path) -> None:
    class SeCae(EjecutorSimulado):
        def programar(self, encargo: Encargo) -> Entrega:
            raise ConnectionError("se cerró")

    s = Sistema(tmp_path, SeCae())
    with pytest.raises(ConnectionError):
        s.aprobar_plan(s.hasta_plan())
    otro = Sistema(tmp_path)
    assert otro.bitacora.leer("tienda.T").estado is Estado.PROGRAMANDO
    assert otro.servicio.continuar("tienda.T").estado is Estado.PR_POR_APROBAR


def test_la_bitacora_detecta_conflictos_y_no_se_edita(tmp_path: Path) -> None:
    s = Sistema(tmp_path)
    t = s.hasta_plan()
    viejo = Tarea.reconstruir(t.eventos[:2])
    momento = t.eventos[0].momento
    with pytest.raises(Conflicto):
        s.bitacora.guardar(2, viejo.cancelar("", actor=YO, clave="z", momento=momento))
    with pytest.raises(Conflicto):
        s.servicio.crear("tienda", "T", HISTORIA, Riesgo.BAJO, actor=YO, clave="otra")
    with pytest.raises(NoExiste):
        s.bitacora.leer("nada")
    base = sqlite3.connect(tmp_path / "bitacora.sqlite")
    for orden in ("UPDATE eventos SET actor = 'x'", "DELETE FROM eventos"):
        with pytest.raises(sqlite3.IntegrityError, match="bitácora"):
            base.execute(orden)
    base.close()


def test_un_plan_de_una_vuelta_anterior_se_descarta(tmp_path: Path) -> None:
    """La tarea se bloquea y se reanuda mientras el agente planea: su plan ya no sirve."""
    bitacora = BitacoraSqlite(tmp_path / "bitacora.sqlite")
    pedidos: list[Encargo] = []

    class Lento(EjecutorSimulado):
        def planear(self, encargo: Encargo) -> Entrega:
            pedidos.append(encargo)
            if len(pedidos) > 1:
                return super().planear(encargo)
            t = bitacora.leer("tienda.T")
            momento = t.eventos[-1].momento
            ci = Actor(Clase.SISTEMA, "ci")
            fin = t.registrar_consumo(0, Decimal(2), actor=ci, clave="gasto", momento=momento)
            fin = fin.reanudar(Limites(costo=Decimal(9)), actor=YO, clave="r", momento=momento)
            bitacora.guardar(len(t.eventos), fin)
            return Entrega("plan viejo", self._consumo, ("src/",))

    t = Sistema(tmp_path, Lento()).hasta_plan()
    assert len(pedidos) == 2
    assert t.estado is Estado.PLAN_POR_APROBAR
    assert t.plan and "plan viejo" not in bitacora.leer_texto(t.plan)


def test_al_retomar_no_se_repite_lo_que_ya_termino(tmp_path: Path) -> None:
    probadas: list[str] = []
    termino = threading.Event()

    class SeCaeSeguridad(EjecutorSimulado):
        def probar(self, encargo: Encargo, commit: str) -> Informe:
            probadas.append(commit)
            termino.set()
            return super().probar(encargo, commit)

        def revisar_seguridad(self, encargo: Encargo, commit: str) -> Informe:
            assert termino.wait(5)
            if len(probadas) == 1 and not caida:
                caida.append(True)
                raise ConnectionError("se cerró")
            return super().revisar_seguridad(encargo, commit)

    caida: list[bool] = []
    s = Sistema(tmp_path, SeCaeSeguridad())
    with pytest.raises(ConnectionError):
        s.aprobar_plan(s.hasta_plan())
    assert Sistema(tmp_path, SeCaeSeguridad()).servicio.continuar("tienda.T").estado is (
        Estado.PR_POR_APROBAR
    )
    assert len(probadas) == 1


def test_el_informe_no_mezcla_entregas_distintas(tmp_path: Path) -> None:
    class FallaLaSegunda(EjecutorSimulado):
        def probar(self, encargo: Encargo, commit: str) -> Informe:
            return Informe(encargo.intento != 2, "", self._consumo)

    s = Sistema(tmp_path, FallaLaSegunda())
    t = s.aprobar_plan(s.hasta_plan())
    assert t.commit
    t = s.servicio.pedir_cambios("tienda.T", t.commit, "Renombrar", actor=YO, clave="cambios")
    detalles = [e.datos["detalle"] for e in t.eventos if e.tipo is Tipo.VERIFICACION_REGISTRADA]
    assert ["revisor" in d for d in detalles] == [True, False, True]


def test_el_programador_recibe_la_razon_y_corrige(tmp_path: Path) -> None:
    recibidos: list[str] = []

    class SeSaleUnaVez(EjecutorSimulado):
        def programar(self, encargo: Encargo) -> Entrega:
            recibidos.append(encargo.comentario)
            entrega = super().programar(encargo)
            if encargo.intento == 1:
                return replace(entrega, archivos=("src/a.py", ".github/workflows/ci.yml"))
            return entrega

    s = Sistema(tmp_path, SeSaleUnaVez(fallos=2))
    t = s.aprobar_plan(s.hasta_plan())
    assert (t.estado, t.fallos) == (Estado.PR_POR_APROBAR, 2)
    assert recibidos[0] == ""
    assert "ci.yml" in recibidos[1]
    assert "Falla 1 prueba" in recibidos[2]
    avisos = [p for p in s.bitacora.desde("tienda.T", 0) if p.tipo == "tarea.entrega_rechazada"]
    assert "ci.yml" in avisos[0].datos["detalle"]


def test_si_un_agente_se_detiene_se_cobra_y_se_puede_reintentar(tmp_path: Path) -> None:
    class SeDetiene(EjecutorSimulado):
        def planear(self, encargo: Encargo) -> Entrega:
            assert encargo.costo_restante == Decimal(2)
            raise NoTermino("Llegó al límite de vueltas", Consumo(5, Decimal("0.30")))

    s = Sistema(tmp_path, SeDetiene())
    with pytest.raises(NoTermino):
        s.hasta_plan()
    t = s.bitacora.leer("tienda.T")
    assert (t.estado, t.costo) == (Estado.PLANEANDO, Decimal("0.30"))
    fin = [p for p in s.bitacora.desde("tienda.T", 0) if p.tipo == "agente.fin"][-1]
    assert (fin.datos["resultado"], fin.datos["detalle"]) == ("error", "Llegó al límite de vueltas")
    assert Sistema(tmp_path).servicio.continuar("tienda.T").estado is Estado.PLAN_POR_APROBAR


def test_el_agente_sabe_cuando_ya_no_hace_falta(tmp_path: Path) -> None:
    visto: list[bool] = []

    class Mira(EjecutorSimulado):
        def planear(self, encargo: Encargo) -> Entrega:
            visto.append(encargo.sigue())
            t = s.bitacora.leer("tienda.T")
            fin = t.cancelar("", actor=YO, clave="fin", momento=t.eventos[-1].momento)
            s.bitacora.guardar(len(t.eventos), fin)
            visto.append(encargo.sigue())
            raise NoTermino("Se detuvo porque la tarea cambió", Consumo(1, Decimal("0.10")))

    s = Sistema(tmp_path, Mira())
    with pytest.raises(NoTermino):
        s.hasta_plan()
    assert visto == [True, False]
    t = s.bitacora.leer("tienda.T")
    assert (t.estado, t.costo) == (Estado.CANCELADA, Decimal("0.10"))
    avisos = s.bitacora.desde("tienda.T", 0)
    assert "interrumpido" in [p.datos.get("resultado") for p in avisos]


def test_el_revisor_recibe_la_evidencia_y_la_persona_lo_que_dijo_el_programador(
    tmp_path: Path,
) -> None:
    vistos: list[Encargo] = []

    class ConDetalle(EjecutorSimulado):
        def programar(self, encargo: Encargo) -> Entrega:
            return replace(super().programar(encargo), nota="Desvío: usé otro puerto")

        def probar(self, encargo: Encargo, commit: str) -> Informe:
            vistos.append(encargo)
            return replace(super().probar(encargo, commit), evidencia="POST /tasks devolvió 201")

        def revisar(self, encargo: Encargo, commit: str) -> Informe:
            vistos.append(encargo)
            return super().revisar(encargo, commit)

    s = Sistema(tmp_path, ConDetalle())
    t = s.aprobar_plan(s.hasta_plan())
    assert t.estado is Estado.PR_POR_APROBAR
    pruebas, revisor = vistos
    assert "POST /tasks devolvió 201" in "".join(revisor.informes)
    fin = [p.datos for p in s.bitacora.desde("tienda.T", 0) if p.tipo == "agente.fin"]
    assert "otro puerto" in next(d["detalle"] for d in fin if d["agente"] == "programador")
    recibido = f"{pruebas}{revisor}"
    assert "otro puerto" not in recibido, "Quien revisa juzga el código, no las explicaciones"
