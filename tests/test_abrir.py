"""El programa que abre la sala con una historia ya cargada."""

import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from apoyo import TIENDA, git

sys.path.insert(0, str(Path(__file__).parents[1] / "herramientas"))
import abrir

from plataforma.adaptadores.bitacora_sqlite import BitacoraSqlite
from plataforma.adaptadores.repositorio_git import Archivo, RepositorioGit
from plataforma.dominio import Actor, Clase, Riesgo, Tarea, huella

YO = Actor(Clase.PERSONA, "yo")


def preparar(carpeta: Path) -> tuple[BitacoraSqlite, Tarea]:
    bitacora = BitacoraSqlite(carpeta / "bitacora.sqlite")
    momento = datetime(2026, 12, 30, tzinfo=UTC)
    t = Tarea.crear(TIENDA, "HU-01", "Vender", Riesgo.BAJO, actor=YO, clave="1", momento=momento)
    bitacora.guardar_texto("Vender")
    bitacora.guardar(0, t)
    return bitacora, t


def test_cada_cambio_deja_un_informe_que_se_puede_leer(tmp_path: Path) -> None:
    bitacora, t = preparar(tmp_path)
    entregas = abrir.Entregas(bitacora, tmp_path / "entregas", lambda _: "+codigo\n")
    entregas.actualizar()
    informe = tmp_path / "entregas/tienda.HU-01/informe.md"
    assert "Estado: lista" in informe.read_text(encoding="utf-8")
    antes = informe.stat().st_mtime_ns
    entregas.actualizar()
    assert informe.stat().st_mtime_ns == antes, "Solo escribe cuando algo cambió"

    momento = t.eventos[0].momento
    bitacora.publicar(t.id, "agente.nota", momento, {"agente": "pruebas", "texto": "Lee ñ"})
    fin = t.aprobar_historia(huella("Vender"), actor=YO, clave="2", momento=momento)
    fin = fin.registrar_consumo(
        3, Decimal("0.10"), actor=Actor(Clase.SISTEMA, "x"), clave="3", momento=momento
    )
    bitacora.guardar(1, fin)
    entregas.actualizar()
    texto = informe.read_text(encoding="utf-8")
    assert "Estado: planeando" in texto
    assert "pruebas: Lee ñ" in texto
    assert "0.10" in texto
    assert not (informe.parent / "cambio.diff").exists(), "Todavía no hay código"


def test_la_historia_viene_del_repositorio_o_de_un_archivo(tmp_path: Path) -> None:
    ruta = tmp_path / "HU-09.md"
    ruta.write_text("# Buscar\n", encoding="utf-8")
    assert abrir.leer_historia(str(ruta)) == ("HU-09", "# Buscar\n")
    with pytest.raises(SystemExit, match="No encuentro"):
        abrir.leer_historia(str(tmp_path / "nada.md"))


def test_no_arranca_si_se_cobraria_a_la_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "valor-ficticio")
    with pytest.raises(SystemExit, match="ANTHROPIC_API_KEY"):
        abrir.revisar_sesion()


def test_el_informe_incluye_el_codigo_que_cambio(tmp_path: Path) -> None:
    origen = tmp_path / "origen"
    origen.mkdir()
    (origen / "a.txt").write_text("uno\n")
    for orden in (["init", "-qb", "main"], ["add", "-A"], ["commit", "-qm", "uno"]):
        subprocess.run([*git(origen), *orden], check=True)
    _, t = preparar(tmp_path)
    carpeta = tmp_path / "repos" / "a__tienda.git"
    carpeta.parent.mkdir()
    repo = RepositorioGit(carpeta, str(origen))
    repo.actualizar()
    arbol = repo.arbol(repo.base("HU-01")) | {"b.txt": Archivo(b"dos\n")}
    commit = repo.guardar("HU-01", arbol, "Entrega")
    assert "+dos" in abrir._cambio(tmp_path, replace(t, commit=commit))
    assert abrir._cambio(tmp_path, replace(t, commit="abc123")) == "", "Commit simulado"
