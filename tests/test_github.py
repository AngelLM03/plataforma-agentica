"""La identidad en GitHub, con un GitHub falso."""

import json
import sys
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from plataforma.adaptadores.github_app import AppGithub, FalloGithub, Identidad

sys.path.insert(0, str(Path(__file__).parents[1] / "herramientas"))
import conectar_github
import probar_limites

LLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PEM = LLAVE.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.TraditionalOpenSSL,
    serialization.NoEncryption(),
).decode()
YO = Identidad(7, "agentes-x", PEM)
JUSTOS = {"contents": "write", "pull_requests": "write", "metadata": "read"}


class GithubFalso:
    def __init__(self, repos: list[str], **instalacion: Any) -> None:
        self.repos = repos
        self.instalacion = {
            "id": 1,
            "account": {"login": "a"},
            "repository_selection": "selected",
            "permissions": JUSTOS,
        } | instalacion
        self.reglas: list[dict[str, str]] = [{"type": "pull_request"}]
        self.alcances: list[Any] = []

    def __call__(self, metodo: str, ruta: str, permiso: str, cuerpo: Any) -> Any:
        if ruta.startswith("/installation/repositories") or "/rules/" in ruta:
            assert permiso == "temporal"
            repos = {"repositories": [{"full_name": r} for r in self.repos]}
            return self.reglas if "/rules/" in ruta else repos
        firmado = jwt.decode(permiso, LLAVE.public_key(), algorithms=["RS256"])
        assert firmado["iss"] == "7" and firmado["exp"] - firmado["iat"] <= 600
        if ruta.endswith("/access_tokens"):
            self.alcances.append(cuerpo)
            return {"token": "temporal"}
        return [self.instalacion] if ruta.startswith("/app/installations") else self.instalacion


def test_la_identidad_justa_no_tiene_problemas() -> None:
    assert AppGithub(YO, GithubFalso(["A/Uno"])).problemas(["a/uno"]) == []


@pytest.mark.parametrize(
    ("falso", "problema"),
    [
        (GithubFalso([]), "Falta darle acceso a a/uno"),
        (GithubFalso(["a/uno", "a/plataforma"]), "Sobra el acceso a a/plataforma"),
        (GithubFalso(["a/uno"], repository_selection="all"), "todos los repositorios"),
        (GithubFalso(["a/uno"], permissions=JUSTOS | {"workflows": "write"}), "workflows"),
        (GithubFalso(["a/uno"], permissions=JUSTOS | {"metadata": "write"}), "metadata"),
    ],
)
def test_se_nota_cuando_la_identidad_alcanza_de_mas_o_de_menos(
    falso: GithubFalso, problema: str
) -> None:
    assert problema in " ".join(AppGithub(YO, falso).problemas(["a/uno"]))


def test_cada_permiso_sirve_para_un_solo_repositorio() -> None:
    falso = GithubFalso(["a/uno", "a/dos"])
    assert AppGithub(YO, falso).permiso("a/uno") == "temporal"
    esperado = {"contents": "write", "pull_requests": "write"}
    assert falso.alcances == [{"repositories": ["uno"], "permissions": esperado}]


def test_se_sabe_si_la_identidad_podria_integrar() -> None:
    falso = GithubFalso(["a/uno"])
    assert AppGithub(YO, falso).puede_integrar("a/uno")
    falso.reglas.append({"type": "update"})
    assert not AppGithub(YO, falso).puede_integrar("a/uno")


def test_la_clave_no_se_muestra() -> None:
    assert "PRIVATE" not in f"{YO!r} {YO}"


@pytest.fixture
def casa(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    return tmp_path


def test_el_recorrido_guarda_la_clave_fuera_del_proyecto(
    casa: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pedidos: list[str] = []

    def pedir(metodo: str, ruta: str, permiso: str, cuerpo: Any = None) -> Any:
        pedidos.append(ruta)
        return {"id": 7, "slug": "agentes-x", "pem": PEM, "webhook_secret": "no se guarda"}

    monkeypatch.setattr(conectar_github, "pedir", pedir)
    a = conectar_github.Asistente(["a/uno"], None)
    assert a.estado in a.pagina("/")[1]
    assert a.pagina("/creada?code=abc&state=otro")[0] == 403
    assert a.pagina(f"/creada?code=../x&state={a.estado}")[0] == 400
    assert pedidos == []
    codigo, destino = a.pagina(f"/creada?code=abc123&state={a.estado}")
    assert (codigo, destino) == (303, "https://github.com/apps/agentes-x/installations/new")
    assert pedidos == ["/app-manifests/abc123/conversions"]
    archivo = conectar_github.archivo_identidad()
    assert archivo.is_relative_to(casa)
    assert "no se guarda" not in archivo.read_text("utf-8")
    assert conectar_github.leer_identidad() == YO


def test_la_identidad_pide_solo_lo_necesario() -> None:
    m = conectar_github.manifiesto("AngelLM03")
    assert m["default_permissions"] == {"contents": "write", "pull_requests": "write"}
    assert (m["public"], m["default_events"]) == (False, [])
    assert json.dumps(m)


class GithubConReglas:
    """Un repositorio donde se puede elegir qué control falla."""

    def __init__(self, permite: str = "", codigo: int = 403) -> None:
        self.permite = permite
        self.codigo = codigo
        self.cerrados = 0
        self.listo = True

    def __call__(self, metodo: str, ruta: str, permiso: str, cuerpo: Any) -> Any:
        prohibido = {"/merge": "integrar", "/refs/heads/main": "main", "a/plataforma/": "ajeno"}
        nombre = next((n for parte, n in prohibido.items() if parte in ruta), "")
        if nombre and metodo != "GET" and nombre != self.permite:
            raise FalloGithub("no", self.codigo)
        if cuerpo == {"state": "closed"}:
            self.cerrados += 1
        return {
            "object": {"sha": "m"},
            "tree": {"sha": "t"},
            "sha": "c",
            "number": 5,
            "mergeable": self.listo,
        }


class SoloPermiso:
    def permiso(self, repo: str) -> str:
        return "temporal"


@pytest.mark.parametrize(
    ("permite", "fallan"), [("", []), ("integrar", [0]), ("main", [1]), ("ajeno", [2])]
)
def test_se_nota_si_un_control_de_github_falta(permite: str, fallan: list[int]) -> None:
    github = GithubConReglas(permite)
    vistos = probar_limites.probar(SoloPermiso(), "a/uno", "a/plataforma", github)  # type: ignore[arg-type]
    assert [i for i, (_, negado) in enumerate(vistos) if not negado] == fallan
    assert github.cerrados == 1


def test_un_error_de_red_no_cuenta_como_control() -> None:
    github = GithubConReglas(codigo=502)
    with pytest.raises(FalloGithub):
        probar_limites.probar(SoloPermiso(), "a/uno", "a/plataforma", github)  # type: ignore[arg-type]
    assert github.cerrados == 1


def test_un_pr_que_no_se_puede_integrar_no_prueba_nada() -> None:
    github = GithubConReglas()
    github.listo = False
    with pytest.raises(FalloGithub, match="no quedó listo"):
        probar_limites.probar(SoloPermiso(), "a/uno", "a/plataforma", github)  # type: ignore[arg-type]
    assert github.cerrados == 1
