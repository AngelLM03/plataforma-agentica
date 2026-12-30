from pathlib import Path

import pytest

from plataforma.adaptadores.bitacora_sqlite import BitacoraSqlite
from plataforma.adaptadores.iniciativas_toml import IniciativasToml
from plataforma.aplicacion.puertos import Conflicto, NoExiste
from plataforma.aplicacion.servicio import Servicio
from plataforma.dominio import Actor, Clase, ReglaIncumplida, Riesgo

YO = Actor(Clase.PERSONA, "yo")
TIENDA = '[tienda]\nnombre = "Tienda"\nrepo = "a/tienda"\n'
BLOG = '[blog]\nnombre = "Blog"\nrepo = "a/blog"\n'


class Anota:
    def __init__(self) -> None:
        self.avances: list[str] = []

    def avanzar(self, id: str) -> None:
        self.avances.append(id)


def armar(carpeta: Path, texto: str) -> tuple[Servicio, Anota]:
    ruta = carpeta / "iniciativas.toml"
    ruta.write_text(texto, encoding="utf-8")
    anota = Anota()
    return Servicio(BitacoraSqlite(carpeta / "b.sqlite"), anota, IniciativasToml(ruta)), anota


def test_dos_iniciativas_pueden_tener_su_propia_hu_01(tmp_path: Path) -> None:
    servicio, _ = armar(tmp_path, TIENDA + BLOG)
    a = servicio.crear("tienda", "HU-01", "Vender", Riesgo.BAJO, actor=YO, clave="1")
    b = servicio.crear("blog", "HU-01", "Publicar", Riesgo.BAJO, actor=YO, clave="2")
    assert (a.codigo, a.repo) == ("HU-01", "a/tienda")
    assert (b.codigo, b.repo) == ("HU-01", "a/blog")
    assert a.id != b.id
    with pytest.raises(Conflicto, match="Ya existe"):
        servicio.crear("blog", "HU-01", "Otra", Riesgo.BAJO, actor=YO, clave="3")


def test_una_iniciativa_desconocida_se_rechaza(tmp_path: Path) -> None:
    servicio, _ = armar(tmp_path, TIENDA)
    with pytest.raises(NoExiste, match="blog"):
        servicio.crear("blog", "HU-01", "Publicar", Riesgo.BAJO, actor=YO, clave="1")


@pytest.mark.parametrize("despues", [BLOG, TIENDA.replace("a/tienda", "a/otro") + BLOG])
def test_si_el_repo_deja_de_estar_permitido_nadie_trabaja_en_el(
    tmp_path: Path, despues: str
) -> None:
    servicio, _ = armar(tmp_path, TIENDA)
    t = servicio.crear("tienda", "HU-01", "Vender", Riesgo.BAJO, actor=YO, clave="1")
    servicio.aprobar_historia(t.id, t.historia, actor=YO, clave="2")

    servicio, anota = armar(tmp_path, despues)
    assert servicio.retomar() == []
    with pytest.raises(ReglaIncumplida, match="a/tienda"):
        servicio.continuar(t.id)
    assert anota.avances == []
    assert servicio.cancelar(t.id, "", actor=YO, clave="3").estado == "cancelada"


def test_no_se_guarda_una_decision_sobre_un_repo_no_permitido(tmp_path: Path) -> None:
    servicio, _ = armar(tmp_path, TIENDA)
    t = servicio.crear("tienda", "HU-01", "Vender", Riesgo.BAJO, actor=YO, clave="1")
    servicio, _ = armar(tmp_path, BLOG)
    with pytest.raises(ReglaIncumplida):
        servicio.aprobar_historia(t.id, t.historia, actor=YO, clave="2")
    assert BitacoraSqlite(tmp_path / "b.sqlite").leer(t.id).estado == "lista"


@pytest.mark.parametrize(
    ("texto", "error"),
    [
        ("", "ninguna"),
        ('[x]\nrepo = "a/b"\n', "nombre"),
        ('[x]\nnombre = "X"\nrepo = "a/b"\nrama = "z"\n', "rama"),
        (TIENDA + TIENDA.replace("[tienda]", "[otra]").replace("a/t", "A/T"), "a/tienda"),
        ('[x]\nnombre = "X"\nrepo = "a/plataforma-agentica"\n', "plataforma"),
    ],
)
def test_una_lista_mal_escrita_no_deja_arrancar(tmp_path: Path, texto: str, error: str) -> None:
    ruta = tmp_path / "i.toml"
    ruta.write_text(texto, encoding="utf-8")
    with pytest.raises(ReglaIncumplida, match=error):
        IniciativasToml(ruta)


def test_la_lista_del_repositorio_es_valida() -> None:
    lista = IniciativasToml(Path(__file__).parents[2] / "iniciativas.toml")
    assert [i.repo for i in lista.todas()] == ["AngelLM03/LM-Dev"]
