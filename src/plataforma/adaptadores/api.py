"""API local para la Sala de agentes.

Quien tiene la clave actúa como la persona dueña. Los agentes nunca reciben esa clave.
"""

import asyncio
import json
import mimetypes
import time
from collections.abc import AsyncIterator, Callable
from hmac import compare_digest
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.base import RequestResponseEndpoint
from starlette.middleware.trustedhost import TrustedHostMiddleware

from plataforma.aplicacion.entrega import Entregador
from plataforma.aplicacion.publicacion import VERSION
from plataforma.aplicacion.puertos import (
    Bitacora,
    Conflicto,
    Iniciativas,
    NoExiste,
    Publicaciones,
    Publicado,
)
from plataforma.aplicacion.servicio import Servicio
from plataforma.dominio import Actor, Clase, Limites, ReglaIncumplida, Riesgo, Tarea

PERSONA = Actor(Clase.PERSONA, "persona-duena")
_LATIDO = 5.0
_CONSULTA = 0.2
_WEB = Path(__file__).parents[1] / "web"
# Windows puede tener otros en su registro, y el navegador rechazaría los archivos.
_TIPOS = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2"}
_PROTECCIONES = {
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


class NuevaTarea(BaseModel):
    iniciativa: str = Field(max_length=30)
    codigo: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    historia: str = Field(min_length=1, max_length=20_000)
    riesgo: Riesgo


class Orden(BaseModel):
    orden: Literal[
        "aprobar_historia",
        "aprobar_plan",
        "pedir_cambios",
        "integrar",
        "cancelar",
        "continuar",
        "reanudar",
        "publicar",
    ]
    version: str = Field(default="", max_length=200)
    comentario: str = Field(default="", max_length=5_000)


def crear_api(
    servicio: Servicio,
    bitacora: Bitacora,
    publicaciones: Publicaciones,
    iniciativas: Iniciativas,
    clave: str,
    web: Path = _WEB,
    entregador: Entregador | None = None,
) -> FastAPI:
    entregas = entregador or Entregador(bitacora, publicaciones)
    if len(clave) < 24:
        raise ValueError("La clave de la API necesita al menos 24 caracteres")

    def autorizar(authorization: Annotated[str, Header()] = "") -> None:
        if not compare_digest(authorization.encode(), f"Bearer {clave}".encode()):
            raise HTTPException(401, "Falta la clave o no es correcta")

    api = FastAPI(
        title="Plataforma agéntica",
        dependencies=[Depends(autorizar)],
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    # Evita que una página ajena use un dominio falso para hablar con esta API local.
    api.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @api.middleware("http")
    async def proteger(peticion: Request, seguir: RequestResponseEndpoint) -> Response:
        respuesta = await seguir(peticion)
        respuesta.headers.update(_PROTECCIONES)
        return respuesta

    @api.exception_handler(NoExiste)
    async def no_existe(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 404)

    @api.exception_handler(ReglaIncumplida)
    @api.exception_handler(Conflicto)
    async def no_se_puede(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @api.get("/api/iniciativas")
    def listar_iniciativas() -> list[dict[str, str]]:
        # Dice si aprobar un cambio abre su PR.
        publica = "si" if entregas.publica else ""
        return [
            {"id": i.id, "nombre": i.nombre, "repo": i.repo, "publica": publica}
            for i in iniciativas.todas()
        ]

    @api.get("/api/tareas")
    def listar() -> list[dict[str, str]]:
        return [_resumen(bitacora.leer(id)) for id in bitacora.tareas()]

    @api.post("/api/tareas", status_code=201)
    def crear(
        nueva: NuevaTarea, idempotency_key: Annotated[str, Header(min_length=8, max_length=100)]
    ) -> dict[str, str]:
        tarea = servicio.crear(
            nueva.iniciativa,
            nueva.codigo,
            nueva.historia,
            nueva.riesgo,
            actor=PERSONA,
            clave=idempotency_key,
        )
        return _detalle(tarea, bitacora)

    @api.get("/api/tareas/{id}")
    def ver(id: str) -> dict[str, str]:
        return _detalle(bitacora.leer(id), bitacora)

    @api.get("/api/tareas/{id}/cambio")
    def cambio(id: str) -> dict[str, str]:
        commit = bitacora.leer(id).commit or ""
        return {"commit": commit, "diferencia": entregas.cambio(id)}

    def integrar(id: str, commit: str, clave: str) -> Tarea:
        tarea = servicio.integrar(id, commit, actor=PERSONA, clave=clave)
        entregas.abrir_pr(id)
        return tarea

    def publicar(id: str) -> Tarea:
        entregas.reintentar(id)
        return bitacora.leer(id)

    @api.post("/api/tareas/{id}/ordenes")
    def ordenar(
        id: str,
        o: Orden,
        idempotency_key: Annotated[str, Header(min_length=8, max_length=100)],
    ) -> dict[str, str]:
        quien: dict[str, Any] = {"actor": PERSONA, "clave": idempotency_key}
        acciones: dict[str, Callable[[], Tarea]] = {
            "aprobar_historia": lambda: servicio.aprobar_historia(id, o.version, **quien),
            "aprobar_plan": lambda: servicio.aprobar_plan(id, o.version, **quien),
            "pedir_cambios": lambda: servicio.pedir_cambios(id, o.version, o.comentario, **quien),
            "integrar": lambda: integrar(id, o.version, idempotency_key),
            "cancelar": lambda: servicio.cancelar(id, o.comentario, **quien),
            "continuar": lambda: servicio.continuar(id),
            "reanudar": lambda: servicio.reanudar(id, _mas_margen(bitacora.leer(id)), **quien),
            "publicar": lambda: publicar(id),
        }
        bitacora.leer(id)
        return _detalle(acciones[o.orden](), bitacora)

    @api.get("/api/tareas/{id}/eventos")
    def eventos(
        id: str,
        desde: Annotated[int, Query(ge=0)] = 0,
        last_event_id: Annotated[int | None, Header(ge=0)] = None,
    ) -> StreamingResponse:
        bitacora.leer(id)
        inicio = desde if last_event_id is None else last_event_id
        return StreamingResponse(
            _transmitir(publicaciones, id, inicio),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store"},
        )

    # La pantalla no contiene datos: sin la clave solo muestra la entrada.
    if web.is_dir():
        for extension, tipo in _TIPOS.items():
            mimetypes.add_type(tipo, extension)
        api.mount("/", StaticFiles(directory=web, html=True))
    return api


async def _transmitir(publicaciones: Publicaciones, id: str, numero: int) -> AsyncIterator[str]:
    yield ": conectado\n\n"
    ultimo = time.monotonic()
    while True:
        avisos = await asyncio.to_thread(publicaciones.desde, id, numero)
        for aviso in avisos:
            numero = aviso.numero
            yield f"id: {numero}\ndata: {json.dumps(_aviso(aviso), ensure_ascii=False)}\n\n"
        if avisos:
            ultimo = time.monotonic()
            continue
        if time.monotonic() - ultimo > _LATIDO:
            ultimo = time.monotonic()
            yield ": sigo aquí\n\n"
        await asyncio.sleep(_CONSULTA)


def _mas_margen(t: Tarea) -> Limites:
    """Lo ya consumido más un tope inicial completo. La sala muestra esta cifra antes de pedirlo."""
    margen = Limites()
    return Limites(margen.fallos, t.segundos + margen.segundos, t.costo + margen.costo)


def _aviso(p: Publicado) -> dict[str, Any]:
    return {
        "v": VERSION,
        "numero": p.numero,
        "tarea": p.tarea,
        "tipo": p.tipo,
        "momento": p.momento.isoformat(),
        "datos": dict(p.datos),
    }


def _resumen(t: Tarea) -> dict[str, str]:
    return {
        "id": t.id,
        "codigo": t.codigo,
        "iniciativa": t.iniciativa,
        "repo": t.repo,
        "estado": str(t.estado),
        "fallos": str(t.fallos),
        "segundos": str(t.segundos),
        "costo": str(t.costo),
        "costo_maximo": str(t.limites.costo),
    }


def _detalle(t: Tarea, bitacora: Bitacora) -> dict[str, str]:
    return _resumen(t) | {
        "historia": t.historia,
        "historia_texto": bitacora.leer_texto(t.historia),
        "plan": t.plan or "",
        "plan_texto": bitacora.leer_texto(t.plan) if t.plan else "",
        "commit": t.commit or "",
    }
