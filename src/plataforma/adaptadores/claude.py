"""Agentes reales con Claude Agent SDK.

Claude corre en esta computadora con tu sesión, pero sin ninguna herramienta propia. Solo puede
pedir las de aquí, que actúan dentro de un taller aislado. Así, la sesión nunca entra al lugar
donde se ejecuta código.
"""

import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Protocol

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    ClaudeSDKError,
    HookMatcher,
    ResultMessage,
    SdkMcpTool,
    create_sdk_mcp_server,
)

from plataforma.aplicacion.puertos import Consumo, Encargo, Entrega, Informe, NoTermino
from plataforma.dominio import rechazo_de_cambio

from . import respuestas
from .repositorio_git import Arbol, Archivo, CambioInvalido, RepositorioGit
from .taller_docker import Resultado, TallerRoto

_SERVIDOR = "taller"
_LEER = ("listar", "leer", "buscar")
HERRAMIENTAS = {
    "planificador": _LEER,
    "programador": (*_LEER, "escribir", "borrar", "ejecutar"),
    "pruebas": (*_LEER, "ejecutar"),
    "seguridad": (*_LEER, "ejecutar"),
    "revisor": _LEER,
}
_VUELTAS = {"planificador": 40, "programador": 120, "pruebas": 80, "seguridad": 60, "revisor": 40}
_AHORA = """\
La persona ya aprobó esta historia en la plataforma y también el plan, si aparece arriba. No
vuelvas a pedir esa aprobación. La plataforma crea la rama, el commit y el PR: no los incluyas en
el plan ni intentes hacerlos. Lo demás de las reglas del repositorio sí te aplica.

Trabaja con las herramientas y responde con tu entrega."""
_AL_REVISAR = """\
La plataforma ya comprobó con git que esta copia es el commit exacto y que solo cambiaron archivos
del plan. La copia no trae `.git` a propósito: no lo reportes. El contenedor es Linux y no tiene
red."""
_FINALES = {
    "error_max_turns": "Llegó al límite de vueltas",
    "error_max_budget_usd": "Llegó al límite de gasto",
    "error_max_structured_output_retries": "No respondió con el formato pedido",
}


class Taller(Protocol):
    def ejecutar(self, comando: str, segundos: int = 300) -> Resultado: ...
    def leer(self, ruta: str) -> bytes: ...
    def escribir(self, ruta: str, contenido: str) -> None: ...
    def arbol(self) -> dict[str, Archivo]: ...
    def cerrar(self) -> None: ...


class Cliente(Protocol):
    async def connect(self) -> None: ...
    async def query(self, prompt: str) -> None: ...
    def receive_response(self) -> AsyncIterator[Any]: ...
    async def interrupt(self) -> None: ...
    async def disconnect(self) -> None: ...


Conectar = Callable[[ClaudeAgentOptions, list[SdkMcpTool[Any]]], Cliente]


def _conectar(opciones: ClaudeAgentOptions, herramientas: list[SdkMcpTool[Any]]) -> Cliente:
    opciones.mcp_servers = {_SERVIDOR: create_sdk_mcp_server(_SERVIDOR, tools=herramientas)}
    return ClaudeSDKClient(opciones)


class EjecutorClaude:
    def __init__(
        self,
        repositorios: Mapping[str, RepositorioGit],
        abrir: Callable[[str, Arbol], Taller],
        skills: Path,
        modelo: str | None = None,
        conectar: Conectar = _conectar,
    ) -> None:
        self._repositorios = repositorios
        self._abrir = abrir
        self._modelo = modelo
        self._conectar = conectar
        self._skills = {
            a: (skills / a / "SKILL.md").read_text(encoding="utf-8") for a in HERRAMIENTAS
        }

    def planear(self, encargo: Encargo) -> Entrega:
        repo = self._repositorios[encargo.repo]
        repo.actualizar()
        arbol = repo.arbol(repo.base(encargo.tarea))
        datos, consumo, _ = self._trabajar("planificador", encargo, arbol, arbol)
        return Entrega(respuestas.plan(datos), consumo, tuple(datos["archivos"]))

    def programar(self, encargo: Encargo) -> Entrega:
        repo = self._repositorios[encargo.repo]
        base = repo.base(encargo.tarea)
        arbol = repo.arbol(repo.ultima(encargo.tarea))
        datos, consumo, final = self._trabajar("programador", encargo, repo.arbol(base), arbol)
        try:
            commit = repo.guardar(encargo.tarea, final, f"{encargo.tarea}: {datos['resumen']}")
        except CambioInvalido as error:
            raise NoTermino("El cambio trae un enlace o una ruta no permitida", consumo) from error
        return Entrega(commit, consumo, repo.cambiados(base, commit), respuestas.nota(datos))

    def probar(self, encargo: Encargo, commit: str) -> Informe:
        return self._informar("pruebas", encargo, commit)

    def revisar_seguridad(self, encargo: Encargo, commit: str) -> Informe:
        return self._informar("seguridad", encargo, commit)

    def revisar(self, encargo: Encargo, commit: str) -> Informe:
        return self._informar("revisor", encargo, commit)

    def _informar(self, agente: str, encargo: Encargo, commit: str) -> Informe:
        repo = self._repositorios[encargo.repo]
        base = repo.base(encargo.tarea)
        antes = repo.anterior(encargo.tarea, commit)
        cambio = {
            "lo que ya se comprobó": _AL_REVISAR,
            "cambio por revisar": _acortar(repo.diferencia(base, commit)),
            "lo que cambió desde la entrega anterior": (
                _acortar(repo.diferencia(antes, commit)) if antes else ""
            ),
        }
        datos, consumo, _ = self._trabajar(
            agente, encargo, repo.arbol(base), repo.arbol(commit), cambio
        )
        return Informe(*respuestas.informe(datos), consumo, respuestas.evidencia(datos))

    def _trabajar(
        self,
        agente: str,
        encargo: Encargo,
        base: Arbol,
        arbol: Arbol,
        cambio: Mapping[str, str] | None = None,
    ) -> tuple[dict[str, Any], Consumo, dict[str, Archivo]]:
        inicio = time.monotonic()
        try:
            taller = self._abrir(encargo.repo, arbol)
        except TallerRoto as error:
            raise NoTermino("No se pudo abrir el contenedor", Consumo(0, Decimal(0))) from error
        try:
            datos, costo = asyncio.run(
                self._conversar(agente, encargo, taller, _pedido(encargo, base, cambio or {}))
            )
            gasto = Consumo(round(time.monotonic() - inicio), costo)
            try:
                final = taller.arbol() if agente == "programador" else {}
            except TallerRoto as error:
                raise NoTermino("No se pudo leer el trabajo del contenedor", gasto) from error
        finally:
            taller.cerrar()
        return datos, gasto, final

    async def _conversar(
        self, agente: str, encargo: Encargo, taller: Taller, pedido: str
    ) -> tuple[dict[str, Any], Decimal]:
        inicio = time.monotonic()
        herramientas = _herramientas(agente, encargo, taller)
        with TemporaryDirectory() as vacia:
            opciones = self._opciones(agente, encargo, [h.name for h in herramientas], vacia)
            cliente = self._conectar(opciones, herramientas)
            fin: ResultMessage | None = None
            motivo = "Claude no respondió. Revisa tu sesión y tu conexión"
            try:
                await cliente.connect()
                await cliente.query(pedido)
                escucha = asyncio.ensure_future(_escuchar(cliente))
                while not escucha.done():
                    await asyncio.wait({escucha}, timeout=0.5)
                    if not await asyncio.to_thread(encargo.sigue):
                        motivo = "Se detuvo porque la tarea cambió"
                    elif time.monotonic() - inicio > encargo.segundos_restantes:
                        motivo = "Llegó al límite de tiempo"
                    else:
                        continue
                    if not escucha.done():
                        # Primero el contenedor: corta al instante lo que esté corriendo.
                        await asyncio.to_thread(taller.cerrar)
                        await cliente.interrupt()
                        await asyncio.wait({escucha}, timeout=15)
                        escucha.cancel()
                        if escucha.done() and not escucha.cancelled():
                            fin = escucha.result()
                        raise _no_termino(motivo, inicio, fin)
                fin = escucha.result()
            except ClaudeSDKError as error:
                raise _no_termino(motivo, inicio, fin) from error
            finally:
                await cliente.disconnect()
        if fin is None:
            raise _no_termino(motivo, inicio, fin)
        if fin.is_error or not isinstance(fin.structured_output, dict):
            motivo = _FINALES.get(fin.subtype, "Claude terminó con un error")
            if "/login" in (fin.result or ""):
                motivo = "Falta iniciar sesión en Claude"
            raise _no_termino(motivo, inicio, fin)
        return fin.structured_output, _costo(fin)

    def _opciones(
        self, agente: str, encargo: Encargo, nombres: list[str], carpeta: str
    ) -> ClaudeAgentOptions:
        permitidas = [f"mcp__{_SERVIDOR}__{n}" for n in nombres]
        validas = {*permitidas, "StructuredOutput"}

        async def vigilar(entrada: Any, _id: str | None, _contexto: Any) -> Any:
            if entrada["tool_name"] in validas:
                return {}
            return {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": "Esa herramienta no está permitida aquí",
                }
            }

        return ClaudeAgentOptions(
            tools=[],
            allowed_tools=permitidas,
            permission_mode="dontAsk",
            strict_mcp_config=True,
            setting_sources=[],
            hooks={"PreToolUse": [HookMatcher(hooks=[vigilar])]},
            system_prompt=self._skills[agente],
            output_format={"type": "json_schema", "schema": respuestas.ESQUEMAS[agente]},
            max_turns=_VUELTAS[agente],
            max_budget_usd=float(encargo.costo_restante),
            model=self._modelo,
            cwd=carpeta,
            env={
                "PLATAFORMA_CLAVE": "",
                "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
                "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1",
            },
        )


async def _escuchar(cliente: Cliente) -> ResultMessage | None:
    fin = None
    async for mensaje in cliente.receive_response():
        if isinstance(mensaje, ResultMessage):
            fin = mensaje
        elif isinstance(mensaje, AssistantMessage):
            continue  # Lo que hace se avisa desde las herramientas; lo que piensa no se publica.
    return fin


def _costo(fin: ResultMessage | None) -> Decimal:
    return Decimal(str(round(fin.total_cost_usd or 0, 4))) if fin else Decimal(0)


def _no_termino(motivo: str, inicio: float, fin: ResultMessage | None) -> NoTermino:
    return NoTermino(motivo, Consumo(round(time.monotonic() - inicio), _costo(fin)))


def _pedido(encargo: Encargo, base: Arbol, cambio: Mapping[str, str]) -> str:
    reglas = base.get("AGENTS.md") or base.get("CLAUDE.md")
    partes = {
        "historia": encargo.historia,
        "reglas del repositorio": reglas.contenido.decode(errors="replace") if reglas else "",
        "plan aprobado": encargo.plan,
        "atiende esto primero": encargo.comentario,
        "informes anteriores": "\n\n".join(encargo.informes),
    } | dict(cambio)
    texto = "\n\n".join(f"# {k.capitalize()}\n\n{v}" for k, v in partes.items() if v.strip())
    return f"{texto}\n\n# Ahora\n\n{_AHORA}"


def _acortar(texto: str, maximo: int = 60_000) -> str:
    if len(texto) <= maximo:
        return texto
    return f"{texto[:maximo]}\n[El cambio sigue. Lee los archivos para verlo completo.]"


def _herramientas(agente: str, encargo: Encargo, taller: Taller) -> list[SdkMcpTool[Any]]:
    def leer(a: dict[str, Any]) -> str:
        encargo.avisar(f"Lee {a['ruta']}")
        return _numerar(taller.leer(_ruta(a["ruta"])), int(a.get("desde", 1)))

    def listar(a: dict[str, Any]) -> str:
        pedida = str(a.get("carpeta", "")).strip(" \"'").removeprefix("./").strip("/")
        pedida = "" if pedida == "." else _ruta(pedida)
        encargo.avisar(f"Mira {pedida or 'el proyecto'}")
        carpeta = _comillas(f"./{pedida}" if pedida else ".")
        return taller.ejecutar(
            f"find {carpeta} -path '*/.git' -prune -o -type f -print | sort | head -500", 30
        ).salida

    def buscar(a: dict[str, Any]) -> str:
        encargo.avisar(f"Busca {a['texto']}")
        r = taller.ejecutar(
            f"grep -rnIF -e {_comillas(a['texto'])} . | cut -c1-300 | head -200", 60
        )
        return r.salida or "Sin resultados"

    def cambiable(ruta: str) -> str:
        if rechazo := rechazo_de_cambio((ruta,), encargo.archivos):
            encargo.avisar(f"Se le negó cambiar {ruta}")
            raise ValueError(f"{rechazo}. Si hace falta, detente y dilo en tu entrega")
        return ruta

    def escribir(a: dict[str, Any]) -> str:
        ruta = cambiable(a["ruta"])
        encargo.avisar(f"Escribe {ruta}")
        taller.escribir(ruta, a["contenido"])
        return "Guardado"

    def borrar(a: dict[str, Any]) -> str:
        ruta = cambiable(a["ruta"])
        encargo.avisar(f"Borra {ruta}")
        r = taller.ejecutar(f"rm -- {_comillas(f'./{ruta}')}", 30)
        return r.salida or "Borrado"

    def ejecutar(a: dict[str, Any]) -> str:
        encargo.avisar(f"Ejecuta: {a['comando']}")
        r = taller.ejecutar(a["comando"], max(1, min(600, int(a.get("segundos", 300)))))
        estado = "Se acabó el tiempo" if r.agotado else f"Código de salida {r.codigo}"
        return f"{estado}\n{r.salida}"

    texto, numero = {"type": "string"}, {"type": "integer"}
    todas: dict[str, tuple[str, dict[str, Any], list[str], Callable[[dict[str, Any]], str]]] = {
        "listar": (
            "Lista los archivos de una carpeta. Sin carpeta, lista todo el proyecto.",
            {"carpeta": texto},
            [],
            listar,
        ),
        "leer": (
            "Lee un archivo con líneas numeradas, a partir de `desde`.",
            {"ruta": texto, "desde": numero},
            ["ruta"],
            leer,
        ),
        "buscar": (
            "Busca un texto exacto en todo el proyecto.",
            {"texto": texto},
            ["texto"],
            buscar,
        ),
        "escribir": (
            "Crea un archivo o reemplaza todo su contenido. Solo los que permite el plan.",
            {"ruta": texto, "contenido": texto},
            ["ruta", "contenido"],
            escribir,
        ),
        "borrar": (
            "Borra un archivo. Solo los que permite el plan.",
            {"ruta": texto},
            ["ruta"],
            borrar,
        ),
        "ejecutar": (
            "Ejecuta un comando en la raíz del proyecto. Es sh de Linux, no PowerShell. Sin red.",
            {"comando": texto, "segundos": numero},
            ["comando"],
            ejecutar,
        ),
    }
    return [
        SdkMcpTool(
            nombre,
            todas[nombre][0],
            {"type": "object", "properties": todas[nombre][1], "required": todas[nombre][2]},
            _responder(todas[nombre][3]),
        )
        for nombre in HERRAMIENTAS[agente]
    ]


def _responder(
    trabajo: Callable[[dict[str, Any]], str],
) -> Callable[[Any], Awaitable[dict[str, Any]]]:
    async def responder(argumentos: Any) -> dict[str, Any]:
        try:
            texto, error = await asyncio.to_thread(trabajo, argumentos), False
        except (ValueError, KeyError, TallerRoto) as fallo:
            texto, error = str(fallo), True
        return {"content": [{"type": "text", "text": texto}], "is_error": error}

    return responder


def _ruta(ruta: str) -> str:
    if ruta.startswith("/") or ".." in ruta.split("/") or "\0" in ruta:
        raise ValueError("Usa una ruta dentro del proyecto, sin / al inicio")
    return ruta


def _comillas(texto: str) -> str:
    if "\0" in texto:
        raise ValueError("El texto no es válido")
    return "'" + texto.replace("'", "'\"'\"'") + "'"


def _numerar(contenido: bytes, desde: int) -> str:
    lineas = contenido.decode(errors="replace").splitlines()
    inicio = max(1, desde)
    trozo = lineas[inicio - 1 : inicio + 799]
    texto = "\n".join(f"{n}\t{linea[:2000]}" for n, linea in enumerate(trozo, inicio))
    faltan = len(lineas) - (inicio - 1 + len(trozo))
    return f"{texto}\n[faltan {faltan} líneas]" if faltan > 0 else texto or "[vacío]"
