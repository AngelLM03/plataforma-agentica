import subprocess
from pathlib import Path

import pytest

from plataforma.adaptadores.repositorio_git import (
    ENLACE,
    Archivo,
    CambioInvalido,
    RepositorioGit,
)


@pytest.fixture
def origen(tmp_path: Path) -> Path:
    ruta = tmp_path / "origen"
    (ruta / "src").mkdir(parents=True)
    (ruta / "src/a.py").write_bytes(b"a = 1\r\n")
    (ruta / "src/ñandú b.py").write_bytes(b"x\n")
    (ruta / ".gitignore").write_text("bin/\n*.log\n")
    git = ["git", "-C", str(ruta), "-c", "user.name=x", "-c", "user.email=x@x.invalid"]
    for orden in (["init", "-qb", "main"], ["add", "-A"], ["commit", "-qm", "uno"]):
        subprocess.run([*git, *orden], check=True)
    return ruta


@pytest.fixture
def repo(tmp_path: Path, origen: Path) -> RepositorioGit:
    r = RepositorioGit(tmp_path / "copia.git", str(origen))
    r.actualizar()
    return r


def test_se_calcula_lo_que_cambio(repo: RepositorioGit) -> None:
    base = repo.base("HU-01")
    arbol = repo.arbol(base)
    assert arbol["src/a.py"].contenido == b"a = 1\r\n"
    arbol["src/nuevo.py"] = Archivo(b"n\n")
    arbol["src/a.py"] = Archivo(b"a = 1\r\n", "100755")
    del arbol["src/ñandú b.py"]
    commit = repo.guardar("HU-01", arbol, "Entrega 1")
    assert set(repo.cambiados(base, commit)) == {"src/nuevo.py", "src/a.py", "src/ñandú b.py"}
    assert repo.arbol(commit) == arbol
    assert "+n" in repo.diferencia(base, commit)
    assert repo.ultima("HU-01") == commit
    assert repo.guardar("HU-01", arbol, "Igual") == commit


def test_mover_un_archivo_muestra_ambas_rutas(repo: RepositorioGit) -> None:
    base = repo.base("T")
    arbol = repo.arbol(base)
    arbol["otro/a.py"] = arbol.pop("src/a.py")
    assert set(repo.cambiados(base, repo.guardar("T", arbol, "x"))) == {"otro/a.py", "src/a.py"}


def test_lo_ignorado_se_decide_con_las_reglas_de_main(repo: RepositorioGit) -> None:
    base = repo.base("T")
    arbol = repo.arbol(base) | {
        "src/bin/x.dll": Archivo(b"x"),
        "a.log": Archivo(b"x"),
        "oculto.py": Archivo(b"x"),
        ".gitignore": Archivo(b"oculto.py\n"),
    }
    assert set(repo.cambiados(base, repo.guardar("T", arbol, "x"))) == {".gitignore", "oculto.py"}


def test_no_se_aceptan_enlaces_ni_rutas_de_git(repo: RepositorioGit) -> None:
    arbol = repo.arbol(repo.base("T"))
    malos = {"src/e": Archivo(b"/etc/passwd", ENLACE)}, {".git/config": Archivo(b"x")}
    for malo in (*malos, {"src/../../x": Archivo(b"x")}, {"a\udcff": Archivo(b"x")}):
        with pytest.raises(CambioInvalido):
            repo.guardar("T", arbol | malo, "x")
    assert repo.ultima("T") == repo.base("T")


def test_la_base_no_se_mueve_si_main_avanza(repo: RepositorioGit, origen: Path) -> None:
    base = repo.base("T")
    git = ["git", "-C", str(origen), "-c", "user.name=x", "-c", "user.email=x@x.invalid"]
    subprocess.run([*git, "commit", "-qm", "dos", "--allow-empty"], check=True)
    repo.actualizar()
    assert repo.base("T") == base
    assert repo.base("OTRA") != base


def test_no_se_ejecutan_hooks_ni_configuracion_ajena(
    repo: RepositorioGit, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    marca = tmp_path / "marca"
    gancho = tmp_path / "copia.git/hooks/reference-transaction"
    gancho.parent.mkdir(exist_ok=True)
    gancho.write_text(f"#!/bin/sh\ntouch '{marca}'\n")
    gancho.chmod(0o755)
    monkeypatch.setenv("GIT_DIR", "/no/existe")
    arbol = repo.arbol(repo.base("T")) | {".gitattributes": Archivo(b"* filter=malo\n")}
    repo.guardar("T", arbol, "x")
    assert not marca.exists()
