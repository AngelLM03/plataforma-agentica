import pytest

from plataforma.dominio import Iniciativa, ReglaIncumplida


@pytest.mark.parametrize(
    "repo",
    [
        "AngelLM03/plataforma-agentica",
        "angellm03/Plataforma-Agentica",
        "otra-cuenta/plataforma-agentica",
        "AngelLM03/plataforma-agentica.git",
    ],
)
def test_la_plataforma_nunca_es_una_iniciativa(repo: str) -> None:
    with pytest.raises(ReglaIncumplida, match="plataforma"):
        Iniciativa("x", "X", repo)


@pytest.mark.parametrize(
    "repo", ["", "LM-Dev", "a/b/c", "https://github.com/a/b", "a/..", "../b", "a/b c", "a/b\n"]
)
def test_el_repo_se_escribe_cuenta_y_nombre(repo: str) -> None:
    with pytest.raises(ReglaIncumplida):
        Iniciativa("x", "X", repo)


@pytest.mark.parametrize("id", ["", "Con Espacio", "con.punto", "a/b", "x" * 31])
def test_el_identificador_es_corto_y_sencillo(id: str) -> None:
    with pytest.raises(ReglaIncumplida):
        Iniciativa(id, "X", "a/b")
