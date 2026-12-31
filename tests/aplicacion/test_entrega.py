"""El código aprobado sale como PR, y solo el aprobado."""

import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from apoyo import TIENDA, git
from fastapi.testclient import TestClient
from test_api import CLAVE, Sala

from plataforma.adaptadores.api import crear_api
from plataforma.adaptadores.forja_github import ForjaGithub
from plataforma.adaptadores.github_app import FalloGithub
from plataforma.adaptadores.repositorio_git import Archivo, CambiosGit, RepositorioGit
from plataforma.adaptadores.simulado import EjecutorSimulado
from plataforma.aplicacion.entrega import Entregador, _titulo
from plataforma.aplicacion.puertos import NoPublicado
from plataforma.dominio import Actor, Clase, Riesgo, Tarea


class ForjaFalsa:
    def __init__(self) -> None:
        self.fallas = 0
        self.pedidos: list[tuple[str, ...]] = []

    def abrir_pr(self, *pedido: str) -> str:
        self.pedidos.append(pedido)
        if self.fallas:
            self.fallas -= 1
            raise NoPublicado("GitHub respondió 502")
        return "https://github.com/a/tienda/pull/1"


@pytest.fixture
def mundo(tmp_path: Path) -> Any:
    sala = Sala(tmp_path, EjecutorSimulado())
    forja = ForjaFalsa()
    entregador = Entregador(sala.bitacora, sala.bitacora, None, forja)
    api = crear_api(
        sala.servicio, sala.bitacora, sala.bitacora, _tienda(), CLAVE, entregador=entregador
    )
    sala.http.close()
    sala.http = TestClient(
        api, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {CLAVE}"}
    )
    yield sala, forja
    sala.cerrar()


def _tienda() -> Any:
    from apoyo import SoloTienda

    return SoloTienda()


def _hasta_el_pr(sala: Sala) -> dict[str, str]:
    t = sala.crear()
    sala.ordenar("aprobar_historia", version=t["historia"])
    sala.ordenar("aprobar_plan", version=sala.ver()["plan"])
    return sala.ver()


def _avisos(sala: Sala) -> list[str]:
    return [a.tipo for a in sala.bitacora.desde("tienda.T", 0) if a.tipo.startswith("pr.")]


def test_aprobar_abre_el_pr_de_la_version_aprobada(mundo: Any) -> None:
    sala, forja = mundo
    t = _hasta_el_pr(sala)
    assert forja.pedidos == []
    assert sala.ordenar("integrar", version="otra").status_code == 409
    assert forja.pedidos == [], "Sin aprobación no sale nada"
    assert sala.ordenar("integrar", version=t["commit"]).status_code == 200
    repo, codigo, commit, titulo, cuerpo = forja.pedidos[0]
    assert (repo, codigo, commit) == ("a/tienda", "T", t["commit"])
    assert titulo == "T: Guardar una tarea"
    assert t["commit"] in cuerpo
    assert _avisos(sala) == ["pr.inicio", "pr.abierto"]


def test_si_github_falla_la_aprobacion_queda_y_se_reintenta(mundo: Any) -> None:
    sala, forja = mundo
    t = _hasta_el_pr(sala)
    forja.fallas = 1
    assert sala.ordenar("publicar").status_code == 409
    assert sala.ordenar("integrar", version=t["commit"]).json()["estado"] == "integrada"
    assert _avisos(sala) == ["pr.inicio", "pr.fallo"]
    assert sala.ordenar("publicar").status_code == 200
    assert _avisos(sala)[-1] == "pr.abierto"
    assert forja.pedidos[0] == forja.pedidos[1]


def test_una_tarea_aprobada_antes_no_se_publica_sola(mundo: Any) -> None:
    sala, forja = mundo
    t = _hasta_el_pr(sala)
    from plataforma.adaptadores.api import PERSONA

    sala.servicio.integrar("tienda.T", t["commit"], actor=PERSONA, clave="antes")
    assert sala.ordenar("publicar").status_code == 409
    assert forja.pedidos == []


def test_el_titulo_no_avisa_a_nadie() -> None:
    historia = "\n# T · Avisar a @alguien\n\nDetalle"
    t = Tarea.crear(
        TIENDA,
        "T",
        historia,
        Riesgo.BAJO,
        actor=Actor(Clase.PERSONA, "yo"),
        clave="1",
        momento=datetime.now(UTC),
    )
    assert _titulo(t, historia) == "T · Avisar a alguien"


class AppFalsa:
    def permiso(self, repo: str) -> str:
        return "permiso-ficticio"


class GithubFalso:
    def __init__(self, previos: list[dict[str, Any]] | None = None, sha: str = "") -> None:
        self.previos = previos or []
        self.sha = sha
        self.creados: list[Any] = []

    def __call__(self, metodo: str, ruta: str, permiso: str, cuerpo: Any) -> Any:
        assert permiso == "permiso-ficticio"
        if metodo == "GET":
            assert "head=a:agente/T&" in ruta
            return self.previos
        self.creados.append(cuerpo)
        return {"html_url": "nuevo", "head": {"sha": self.sha}}


@pytest.fixture
def repo(tmp_path: Path) -> tuple[RepositorioGit, Path, str]:
    origen = tmp_path / "origen"
    origen.mkdir()
    (origen / "a.txt").write_text("uno\n")
    for orden in (["init", "-qb", "main"], ["add", "-A"], ["commit", "-qm", "uno"]):
        subprocess.run([*git(origen), *orden], check=True)
    copia = RepositorioGit(tmp_path / "copia.git", str(origen))
    copia.actualizar()
    arbol = copia.arbol(copia.base("T")) | {"b.txt": Archivo(b"dos\n")}
    return copia, origen, copia.guardar("T", arbol, "Entrega")


def _rama(origen: Path) -> str:
    orden = [*git(origen), "for-each-ref", "--format=%(objectname)", "refs/heads/agente/T"]
    return subprocess.run(orden, capture_output=True, text=True, check=True).stdout.strip()


def test_sube_el_commit_exacto_y_abre_el_pr(repo: tuple[RepositorioGit, Path, str]) -> None:
    copia, origen, commit = repo
    assert "+dos" in CambiosGit({"a/t": copia}).cambio("a/t", "T", commit)
    github = GithubFalso(sha=commit)
    forja = ForjaGithub({"a/t": copia}, AppFalsa(), github)  # type: ignore[arg-type]
    assert forja.abrir_pr("a/t", "T", commit, "Título", "Cuerpo") == "nuevo"
    assert _rama(origen) == commit
    assert github.creados == [
        {"title": "Título", "body": "Cuerpo", "head": "agente/T", "base": "main"}
    ]
    configuracion = (origen.parent / "copia.git/config").read_text()
    assert "Authorization" not in configuracion


def test_no_repite_un_pr_ni_acepta_otra_version(repo: tuple[RepositorioGit, Path, str]) -> None:
    copia, origen, commit = repo
    previo = {"html_url": "previo", "state": "closed", "head": {"sha": commit}}
    github = GithubFalso([previo])
    forja = ForjaGithub({"a/t": copia}, AppFalsa(), github)  # type: ignore[arg-type]
    assert forja.abrir_pr("a/t", "T", commit, "t", "c") == "previo"
    assert (github.creados, _rama(origen)) == ([], "")
    otra = ForjaGithub({"a/t": copia}, AppFalsa(), GithubFalso(sha="otro"))  # type: ignore[arg-type]
    with pytest.raises(NoPublicado, match="No lo integres"):
        otra.abrir_pr("a/t", "T", commit, "t", "c")


def test_un_fallo_no_muestra_el_permiso(tmp_path: Path) -> None:
    def rechaza(*_: Any) -> Any:
        raise FalloGithub("GitHub respondió 403", 403)

    perdido = RepositorioGit(tmp_path / "x.git", str(tmp_path / "no-existe"))
    perdido_git = ForjaGithub({"a/t": perdido}, AppFalsa(), GithubFalso())  # type: ignore[arg-type]
    for forja in (perdido_git, ForjaGithub({"a/t": perdido}, AppFalsa(), rechaza)):  # type: ignore[arg-type]
        with pytest.raises(NoPublicado) as error:
            forja.abrir_pr("a/t", "T", "abc", "t", "c")
        assert "permiso-ficticio" not in str(error.value)
        assert error.value.__suppress_context__
