"""Orquestador con LangGraph.

La bitácora es la fuente de verdad. LangGraph decide a quién le toca, corre pasos en paralelo y
guarda las pausas. Cada nodo vuelve a leer la tarea, así que repetir un nodo tras un cierre
inesperado no salta reglas ni duplica entregas.
"""

import operator
from collections.abc import Callable
from dataclasses import replace
from functools import partial
from typing import Annotated, Any, NotRequired, TypedDict
from uuid import uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from plataforma.aplicacion.puertos import (
    Bitacora,
    Consumo,
    Ejecutor,
    Encargo,
    Entrega,
    Informe,
    NoTermino,
    Publicaciones,
)
from plataforma.aplicacion.servicio import ahora, cambiar
from plataforma.dominio import Actor, Clase, Estado, Plan, Tarea, Tipo

_SISTEMA = Actor(Clase.SISTEMA, "orquestador")


class Paso(TypedDict):
    commit: str
    agente: str
    paso: bool
    detalle: str
    evidencia: NotRequired[str]


class Memoria(TypedDict):
    tarea: str
    informes: Annotated[list[Paso], operator.add]


class OrquestadorLangGraph:
    def __init__(
        self,
        bitacora: Bitacora,
        ejecutor: Ejecutor,
        puntos: BaseCheckpointSaver[Any],
        publicaciones: Publicaciones,
    ) -> None:
        self._publicaciones = publicaciones
        self._bitacora = bitacora
        self._ejecutor = ejecutor
        grafo = StateGraph(Memoria)
        grafo.add_node("planear", self._planear)
        grafo.add_node("programar", self._programar)
        grafo.add_node("probar", self._probar)
        grafo.add_node("seguridad", self._seguridad)
        grafo.add_node("revisar", self._revisar)
        grafo.add_node("esperar", self._esperar)
        destinos = ["planear", "programar", "probar", "seguridad", "esperar", END]
        for origen in (START, "planear", "programar", "revisar", "esperar"):
            grafo.add_conditional_edges(origen, self._siguiente, destinos)
        grafo.add_edge(["probar", "seguridad"], "revisar")
        self._grafo = grafo.compile(checkpointer=puntos)

    def avanzar(self, id: str) -> None:
        config: Any = {"configurable": {"thread_id": id}, "recursion_limit": 100}
        actual = self._grafo.get_state(config)
        entrada: Any = {"tarea": id, "informes": []}
        if actual.interrupts:
            entrada = Command(resume=True)
        elif actual.next:
            entrada = None  # El proceso se cerró a medio paso: continúa desde ahí.
        self._grafo.invoke(entrada, config)

    # A quién le toca

    def _siguiente(self, state: Memoria) -> str | list[str]:
        match self._bitacora.leer(state["tarea"]).estado:
            case Estado.PLANEANDO:
                return "planear"
            case Estado.PROGRAMANDO:
                return "programar"
            case Estado.VERIFICANDO:
                return ["probar", "seguridad"]
            case Estado.INTEGRADA | Estado.CANCELADA:
                return END
            case _:
                return "esperar"

    def _esperar(self, state: Memoria) -> dict[str, Any]:
        interrupt(str(self._bitacora.leer(state["tarea"]).estado))
        return {}

    # Trabajo de los agentes

    def _planear(self, state: Memoria) -> dict[str, Any]:
        tarea = self._bitacora.leer(state["tarea"])
        if tarea.estado is Estado.PLANEANDO:
            entrega = self._trabajar(tarea, "planificador", self._ejecutor.planear)
            plan = Plan(entrega.contenido, entrega.archivos)
            self._bitacora.guardar_texto(plan.completo)
            self._entregar(tarea, "planificador", entrega, partial(Tarea.entregar_plan, plan=plan))
        return {}

    def _programar(self, state: Memoria) -> dict[str, Any]:
        tarea = self._bitacora.leer(state["tarea"])
        if tarea.estado is Estado.PROGRAMANDO:
            entrega = self._trabajar(tarea, "programador", self._ejecutor.programar)
            cambio = partial(
                Tarea.entregar_codigo, commit=entrega.contenido, archivos=entrega.archivos
            )
            self._entregar(tarea, "programador", entrega, cambio)
        return {}

    def _probar(self, state: Memoria) -> dict[str, Any]:
        return self._informar(state, "pruebas", self._ejecutor.probar)

    def _seguridad(self, state: Memoria) -> dict[str, Any]:
        return self._informar(state, "seguridad", self._ejecutor.revisar_seguridad)

    def _revisar(self, state: Memoria) -> dict[str, Any]:
        tarea = self._bitacora.leer(state["tarea"])
        if tarea.estado is not Estado.VERIFICANDO or tarea.commit is None:
            return {}
        commit = tarea.commit
        informes = {i["agente"]: i for i in state["informes"] if i["commit"] == commit}
        completos = {"pruebas", "seguridad"} <= informes.keys()
        previos = tuple(
            f"{a}: {i['detalle']}\n{i.get('evidencia', '')}".strip()
            for a, i in sorted(informes.items())
        )
        if completos and all(i["paso"] for i in informes.values()):
            informes |= {
                i["agente"]: i
                for i in self._informar(
                    state,
                    "revisor",
                    lambda e, c: self._ejecutor.revisar(replace(e, informes=previos), c),
                )["informes"]
            }
        paso = "revisor" in informes and all(i["paso"] for i in informes.values())
        detalle = "; ".join(f"{a}: {i['detalle']}" for a, i in sorted(informes.items()))

        def verificar(t: Tarea) -> Tarea:
            if t.estado is not Estado.VERIFICANDO or t.commit != commit:
                return t
            return t.registrar_verificacion(
                commit,
                paso,
                detalle,
                actor=_SISTEMA,
                clave=f"verificacion/{len(t.eventos)}",
                momento=ahora(),
            )

        cambiar(self._bitacora, tarea.id, verificar)
        return {}

    # Apoyo

    def _trabajar[T: (Entrega, Informe)](
        self, tarea: Tarea, agente: str, trabajo: Callable[[Encargo], T]
    ) -> T:
        """Llama al agente y publica cuándo empieza, qué cuenta y cómo termina."""
        comunes = {"agente": agente, "ejecucion": uuid4().hex}

        def publicar(tipo: str, **datos: str) -> None:
            self._publicaciones.publicar(tarea.id, tipo, ahora(), comunes | datos)

        publicar("agente.inicio")
        encargo = replace(
            self._encargo(tarea), avisar=lambda texto: publicar("agente.nota", texto=texto[:500])
        )
        try:
            resultado = trabajo(encargo)
        except NoTermino as error:
            publicar(
                "agente.fin",
                resultado="error" if encargo.sigue() else "interrumpido",
                detalle=error.motivo,
                segundos=str(error.consumo.segundos),
                costo=str(error.consumo.costo),
            )
            self._cobrar(tarea.id, agente, error.consumo)
            raise
        except Exception as error:
            # Solo el tipo: el mensaje podría traer datos que no deben verse.
            publicar("agente.fin", resultado="error", detalle=type(error).__name__)
            raise
        paso = not isinstance(resultado, Informe) or resultado.paso
        publicar(
            "agente.fin",
            resultado="bien" if paso else "con_hallazgos",
            detalle=resultado.detalle if isinstance(resultado, Informe) else resultado.nota,
            segundos=str(resultado.consumo.segundos),
            costo=str(resultado.consumo.costo),
        )
        return resultado

    def _informar(
        self, state: Memoria, agente: str, trabajo: Callable[[Encargo, str], Informe]
    ) -> dict[str, list[Paso]]:
        tarea = self._bitacora.leer(state["tarea"])
        if tarea.estado is not Estado.VERIFICANDO or tarea.commit is None:
            return {"informes": []}
        commit = tarea.commit
        informe = self._trabajar(tarea, agente, lambda e: trabajo(e, commit))
        self._cobrar(tarea.id, agente, informe.consumo)
        return {
            "informes": [
                Paso(
                    commit=commit,
                    agente=agente,
                    paso=informe.paso,
                    detalle=informe.detalle,
                    evidencia=informe.evidencia,
                )
            ]
        }

    def _entregar(
        self, tarea: Tarea, agente: str, entrega: Entrega, orden: Callable[..., Tarea]
    ) -> None:
        """Cobra el trabajo y lo entrega solo si la tarea sigue en el mismo punto."""
        self._cobrar(tarea.id, agente, entrega.consumo)
        vuelta = _vuelta(tarea)

        def aplicar(t: Tarea) -> Tarea:
            if t.estado is not tarea.estado or _vuelta(t) != vuelta:
                return t
            return orden(
                t,
                actor=Actor(Clase.AGENTE, agente),
                clave=f"entrega/{len(t.eventos)}",
                momento=ahora(),
            )

        cambiar(self._bitacora, tarea.id, aplicar)

    def _cobrar(self, id: str, agente: str, consumo: Consumo) -> None:
        cambiar(
            self._bitacora,
            id,
            lambda t: t.registrar_consumo(
                consumo.segundos,
                consumo.costo,
                actor=Actor(Clase.SISTEMA, agente),
                clave=f"consumo/{agente}/{len(t.eventos)}",
                momento=ahora(),
            ),
        )

    def _sigue(self, tarea: Tarea) -> bool:
        actual = self._bitacora.leer(tarea.id)
        return actual.estado is tarea.estado and _vuelta(actual) == _vuelta(tarea)

    def _encargo(self, tarea: Tarea) -> Encargo:
        entregas = sum(
            e.tipo is Tipo.CODIGO_ENTREGADO
            or (e.tipo is Tipo.ENTREGA_RECHAZADA and e.actor.id == "programador")
            for e in tarea.eventos
        )
        return Encargo(
            tarea=tarea.codigo,
            repo=tarea.repo,
            historia=self._bitacora.leer_texto(tarea.historia),
            plan=self._bitacora.leer_texto(tarea.plan) if tarea.plan else "",
            comentario=_pendiente(tarea),
            intento=entregas + (tarea.estado is Estado.PROGRAMANDO),
            archivos=tarea.archivos,
            costo_restante=tarea.limites.costo - tarea.costo,
            segundos_restantes=tarea.limites.segundos - tarea.segundos,
            sigue=lambda: self._sigue(tarea),
        )


def _pendiente(tarea: Tarea) -> str:
    """Lo que el agente debe atender en esta vuelta. Aprobar el plan cierra lo anterior."""
    for e in reversed(tarea.eventos):
        if e.tipo is Tipo.PLAN_APROBADO:
            break
        if e.tipo is Tipo.CAMBIOS_PEDIDOS:
            return e.datos["comentario"]
        if e.tipo is Tipo.ENTREGA_RECHAZADA or e.datos.get("paso") == "no":
            return e.datos["detalle"]
    return ""


def _vuelta(tarea: Tarea) -> int:
    """Cuenta los cambios que no son gasto. Si crece, el trabajo en curso ya no sirve."""
    return sum(e.tipo is not Tipo.CONSUMO_REGISTRADO for e in tarea.eventos)
