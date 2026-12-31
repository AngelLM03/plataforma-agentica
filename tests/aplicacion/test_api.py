import json
import mimetypes
import socket
import sqlite3
import threading
import time
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from apoyo import SoloTienda
from fastapi.testclient import TestClient
from langgraph.checkpoint.sqlite import SqliteSaver

from plataforma.adaptadores.api import crear_api
from plataforma.adaptadores.bitacora_sqlite import BitacoraSqlite
from plataforma.adaptadores.grafo import OrquestadorLangGraph
from plataforma.adaptadores.segundo_plano import EnSegundoPlano
from plataforma.adaptadores.simulado import EjecutorSimulado
from plataforma.aplicacion.puertos import Consumo, Encargo, Entrega
from plataforma.aplicacion.servicio import Servicio

CLAVE = "clave-de-prueba-sin-valor-real"


class Sala:
    """La plataforma completa, atendiendo en un puerto real."""

    def __init__(self, carpeta: Path, ejecutor: EjecutorSimulado) -> None:
        self.bitacora = BitacoraSqlite(carpeta / "b.sqlite")
        base = sqlite3.connect(carpeta / "p.sqlite", check_same_thread=False)
        self.fondo = EnSegundoPlano(
            OrquestadorLangGraph(self.bitacora, ejecutor, SqliteSaver(base), self.bitacora)
        )
        self.servicio = Servicio(self.bitacora, self.fondo, SoloTienda())
        self.enchufe = socket.create_server(("127.0.0.1", 0))
        puerto = self.enchufe.getsockname()[1]
        api = crear_api(self.servicio, self.bitacora, self.bitacora, SoloTienda(), CLAVE)
        self.servidor = uvicorn.Server(
            uvicorn.Config(api, log_level="error", timeout_graceful_shutdown=1)
        )
        self.hilo = threading.Thread(target=self.servidor.run, args=([self.enchufe],))
        self.hilo.start()
        self.http = httpx.Client(
            base_url=f"http://127.0.0.1:{puerto}",
            headers={"Authorization": f"Bearer {CLAVE}"},
            timeout=10,
        )

    def cerrar(self) -> None:
        self.http.close()
        self.servidor.should_exit = True
        self.hilo.join()
        self.fondo.cerrar()

    def crear(self) -> dict[str, str]:
        r = self.http.post(
            "/api/tareas",
            json={
                "iniciativa": "tienda",
                "codigo": "T",
                "historia": "Guardar una tarea",
                "riesgo": "bajo",
            },
            headers={"Idempotency-Key": "crear-0001"},
        )
        assert r.status_code == 201, r.text
        return dict(r.json())

    def ordenar(self, orden: str, clave: str = "", **cuerpo: str) -> httpx.Response:
        return self.http.post(
            "/api/tareas/tienda.T/ordenes",
            json={"orden": orden, **cuerpo},
            headers={"Idempotency-Key": clave or f"{orden}-0001"},
        )

    def ver(self) -> dict[str, str]:
        assert self.fondo.esperar()
        return dict(self.http.get("/api/tareas/tienda.T").json())

    def leer(self, hasta: str, desde: int = 0) -> list[dict[str, Any]]:
        """Lee la transmisión hasta que la tarea llega al estado pedido."""
        avisos: list[dict[str, Any]] = []
        cabeceras = {"Last-Event-ID": str(desde)}
        with self.http.stream("GET", "/api/tareas/tienda.T/eventos", headers=cabeceras) as r:
            assert r.headers["content-type"].startswith("text/event-stream")
            for linea in r.iter_lines():
                if linea.startswith("data: "):
                    avisos.append(json.loads(linea[6:]))
                    if avisos[-1]["datos"].get("estado") == hasta:
                        return avisos
        raise AssertionError("La transmisión se cortó")


@pytest.fixture
def sala(tmp_path: Path) -> Iterator[Sala]:
    s = Sala(tmp_path, EjecutorSimulado(fallos=1))
    yield s
    s.cerrar()


def test_una_tarea_completa_por_la_api(sala: Sala) -> None:
    t = sala.crear()
    assert sala.ordenar("aprobar_historia", version=t["historia"]).status_code == 200
    plan = sala.ver()
    assert plan["estado"] == "plan_por_aprobar"
    assert "Guardar una tarea" in plan["plan_texto"]
    sala.ordenar("aprobar_plan", version=plan["plan"])
    pr = sala.ver()
    assert (pr["estado"], pr["fallos"]) == ("pr_por_aprobar", "1")
    assert sala.ordenar("integrar", version=pr["commit"]).json()["estado"] == "integrada"
    assert [x["id"] for x in sala.http.get("/api/tareas").json()] == ["tienda.T"]


def test_se_ve_en_vivo_lo_que_hace_cada_agente(sala: Sala) -> None:
    t = sala.crear()
    sala.ordenar("aprobar_historia", version=t["historia"])
    avisos = sala.leer("plan_por_aprobar")
    assert [a["tipo"] for a in avisos] == [
        "tarea.creada",
        "tarea.historia_aprobada",
        "agente.inicio",
        "agente.nota",
        "agente.nota",
        "agente.nota",
        "agente.fin",
        "tarea.consumo_registrado",
        "tarea.plan_entregado",
    ]
    assert {a["v"] for a in avisos} == {1}
    assert len({a["datos"]["ejecucion"] for a in avisos if "ejecucion" in a["datos"]}) == 1
    assert avisos[6]["datos"]["costo"] == "0.05"


def test_al_reconectar_no_se_pierde_ni_se_repite_nada(sala: Sala) -> None:
    t = sala.crear()
    sala.ordenar("aprobar_historia", version=t["historia"])
    todos = sala.leer("plan_por_aprobar")
    resto = sala.leer("plan_por_aprobar", desde=todos[3]["numero"])
    assert todos[:4] + resto == todos


def test_sin_la_clave_no_se_entra(sala: Sala) -> None:
    sala.crear()
    for clave in ("", "Bearer", f"Bearer {CLAVE}x", CLAVE):
        for ruta in ("/api/tareas", "/api/tareas/tienda.T", "/api/tareas/tienda.T/eventos"):
            r = sala.http.get(ruta, headers={"Authorization": clave})
            assert r.status_code == 401
    r = sala.http.get("/api/tareas", headers={"Host": "sitio-ajeno.example"})
    assert r.status_code == 400


def test_la_pantalla_se_sirve_sin_datos_y_con_protecciones(tmp_path: Path, sala: Sala) -> None:
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<p>sala</p>", encoding="utf-8")
    api = crear_api(
        sala.servicio, sala.bitacora, sala.bitacora, SoloTienda(), CLAVE, tmp_path / "web"
    )
    cliente = TestClient(api, base_url="http://127.0.0.1")
    r = cliente.get("/")
    assert (r.status_code, r.text) == (200, "<p>sala</p>")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert cliente.get("/api/tareas").status_code == 401
    assert cliente.get("/../b.sqlite").status_code == 404


def test_los_errores_explican_y_no_cambian_nada(sala: Sala) -> None:
    t = sala.crear()
    vieja = sala.ordenar("aprobar_historia", version="otra")
    assert vieja.status_code == 409
    assert "cambió" in vieja.json()["detail"]
    assert sala.ordenar("integrar", version="x").status_code == 409
    assert sala.ver()["estado"] == t["estado"] == "lista"
    assert sala.http.get("/api/tareas/NADA").status_code == 404
    assert sala.http.get("/api/tareas/NADA/eventos").status_code == 404
    alto = sala.http.post(
        "/api/tareas",
        json={"iniciativa": "tienda", "codigo": "R", "historia": "x", "riesgo": "alto"},
        headers={"Idempotency-Key": "crear-0002"},
    )
    assert alto.status_code == 409
    sin_clave = sala.http.post("/api/tareas/tienda.T/ordenes", json={"orden": "cancelar"})
    assert sin_clave.status_code == 422


def test_repetir_la_misma_orden_no_repite_trabajo(sala: Sala) -> None:
    t = sala.crear()
    for _ in range(3):
        assert sala.ordenar("aprobar_historia", version=t["historia"]).status_code == 200
    assert sala.ver()["costo"] == "0.05"


def test_un_error_del_agente_se_publica_sin_su_mensaje(tmp_path: Path) -> None:
    class SeCae(EjecutorSimulado):
        veces = 0

        def planear(self, encargo: Encargo) -> Entrega:
            self.veces += 1
            if self.veces == 1:
                raise ConnectionError("dato privado")
            return super().planear(encargo)

    s = Sala(tmp_path, SeCae())
    try:
        t = s.crear()
        s.ordenar("aprobar_historia", version=t["historia"])
        assert s.ver()["estado"] == "planeando"
        avisos = [dict(p.datos) for p in s.bitacora.desde("tienda.T", 0)]
        assert avisos[-1]["resultado"] == "error"
        assert "privado" not in json.dumps(avisos)
        s.ordenar("continuar")
        assert s.ver()["estado"] == "plan_por_aprobar"
    finally:
        s.cerrar()


def test_cancelar_responde_aunque_un_agente_trabaje(tmp_path: Path) -> None:
    trabajando, seguir = threading.Event(), threading.Event()

    class Lento(EjecutorSimulado):
        def planear(self, encargo: Encargo) -> Entrega:
            trabajando.set()
            assert seguir.wait(10)
            return super().planear(encargo)

    s = Sala(tmp_path, Lento())
    try:
        t = s.crear()
        s.ordenar("aprobar_historia", version=t["historia"])
        assert trabajando.wait(5)
        inicio = time.monotonic()
        assert s.ordenar("cancelar").json()["estado"] == "cancelada"
        assert time.monotonic() - inicio < 2
        seguir.set()
        final = s.ver()
        assert (final["estado"], final["plan"]) == ("cancelada", "")
    finally:
        seguir.set()
        s.cerrar()


def test_al_arrancar_se_retoma_lo_que_quedo_a_medias(tmp_path: Path) -> None:
    class SeCae(EjecutorSimulado):
        def planear(self, encargo: Encargo) -> Entrega:
            raise ConnectionError

    antes = Sala(tmp_path, SeCae())
    t = antes.crear()
    antes.ordenar("aprobar_historia", version=t["historia"])
    assert antes.ver()["estado"] == "planeando"
    antes.cerrar()
    despues = Sala(tmp_path, EjecutorSimulado())
    try:
        assert despues.servicio.retomar() == ["tienda.T"]
        assert despues.ver()["estado"] == "plan_por_aprobar"
        assert despues.servicio.retomar() == []
    finally:
        despues.cerrar()


def test_la_clave_no_puede_ser_corta(sala: Sala) -> None:
    with pytest.raises(ValueError, match="24"):
        crear_api(sala.servicio, sala.bitacora, sala.bitacora, SoloTienda(), "corta")


def test_cada_tarea_dice_en_que_repo_se_trabaja(tmp_path: Path) -> None:
    vistos: list[tuple[str, str]] = []

    class Anota(EjecutorSimulado):
        def planear(self, encargo: Encargo) -> Entrega:
            vistos.append((encargo.tarea, encargo.repo))
            return super().planear(encargo)

    s = Sala(tmp_path, Anota())
    try:
        tienda = {"id": "tienda", "nombre": "Tienda", "repo": "a/tienda", "publica": ""}
        assert s.http.get("/api/iniciativas").json() == [tienda]
        t = s.crear()
        assert (t["codigo"], t["iniciativa"], t["repo"]) == ("T", "tienda", "a/tienda")
        s.ordenar("aprobar_historia", version=t["historia"])
        assert s.leer("plan_por_aprobar")[0]["datos"]["repo"] == "a/tienda"
        assert vistos == [("T", "a/tienda")]
        ajena = s.http.post(
            "/api/tareas",
            json={"iniciativa": "otra", "codigo": "T", "historia": "x", "riesgo": "bajo"},
            headers={"Idempotency-Key": "crear-0003"},
        )
        assert ajena.status_code == 404
    finally:
        s.cerrar()


def test_la_pantalla_carga_aunque_windows_confunda_los_tipos(tmp_path: Path, sala: Sala) -> None:
    (tmp_path / "web").mkdir()
    for nombre in ("a.js", "a.css", "a.woff2"):
        (tmp_path / "web" / nombre).write_text("x", encoding="utf-8")
    for extension in (".js", ".css", ".woff2"):
        mimetypes.add_type("text/plain", extension)  # Así puede venir del registro de Windows.
    api = crear_api(
        sala.servicio, sala.bitacora, sala.bitacora, SoloTienda(), CLAVE, tmp_path / "web"
    )
    cliente = TestClient(api, base_url="http://127.0.0.1")
    tipos = [cliente.get(f"/a.{e}").headers["content-type"] for e in ("js", "css", "woff2")]
    assert [t.split(";")[0] for t in tipos] == ["text/javascript", "text/css", "font/woff2"]


def test_una_tarea_detenida_se_reanuda_con_mas_margen(tmp_path: Path) -> None:
    s = Sala(tmp_path, EjecutorSimulado(consumo=Consumo(60, Decimal("2.10"))))
    try:
        t = s.crear()
        s.ordenar("aprobar_historia", version=t["historia"])
        assert s.ver()["estado"] == "bloqueada"
        assert s.ordenar("reanudar").status_code == 200
        r = s.ver()
        assert (r["estado"], r["costo_maximo"]) == ("bloqueada", "4.10")
        assert s.ordenar("reanudar").status_code == 200  # Repetir la misma orden no suma más.
        assert s.ver()["costo_maximo"] == "4.10"
    finally:
        s.cerrar()
