"""El ejecutor real, con un Claude falso: ninguna prueba llama a un modelo."""

import asyncio
import re
import shlex
import subprocess
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from apoyo import git
from claude_agent_sdk import ClaudeAgentOptions, ResultMessage

from plataforma.adaptadores import claude, respuestas
from plataforma.adaptadores.claude import HERRAMIENTAS, EjecutorClaude
from plataforma.adaptadores.repositorio_git import ENLACE, Archivo, RepositorioGit
from plataforma.adaptadores.taller_docker import Resultado, TallerRoto
from plataforma.aplicacion.puertos import Encargo, NoTermino

SKILLS = Path(__file__).parents[2] / "skills"
PLAN = {
    "resultado": "Buscar tareas",
    "criterios": [{"criterio": "Encuentra por título", "prueba": "Buscar_Encuentra"}],
    "pasos": ["Probar", "Programar"],
    "archivos": ["src/buscar.py", "tests/"],
    "riesgos": [],
    "fuera": [],
    "supuestos": [],
    "dudas": ["¿Distingue mayúsculas?"],
}
CODIGO = {"resumen": "Busca", "evidencia": [], "desvios": [], "sin_comprobar": [], "notas": []}
REVISION = {
    "paso": True,
    "recomendacion": "integrar",
    "cumple": [],
    "desvios": [],
    "hallazgos": [],
    "para_la_persona": "",
}


class TallerFalso:
    def __init__(self, arbol: Any) -> None:
        self.archivos = dict(arbol)
        self.comandos: list[str] = []
        self.cerrado = False

    def ejecutar(self, comando: str, segundos: int = 300) -> Resultado:
        self.comandos.append(comando)
        while comando == "eterno" and not self.cerrado:
            time.sleep(0.05)
        return Resultado(0, "ok")

    def leer(self, ruta: str) -> bytes:
        return self.archivos[ruta].contenido

    def escribir(self, ruta: str, contenido: str) -> None:
        self.archivos[ruta] = Archivo(contenido.encode())

    def arbol(self) -> dict[str, Archivo]:
        return self.archivos

    def cerrar(self) -> None:
        self.cerrado = True


def resultado(datos: Any, **extra: Any) -> ResultMessage:
    comunes: dict[str, Any] = {
        "subtype": "success",
        "duration_ms": 1,
        "duration_api_ms": 1,
        "is_error": False,
        "num_turns": 1,
        "session_id": "x",
        "total_cost_usd": 0.12,
        "structured_output": datos,
    }
    return ResultMessage(**comunes | extra)


class Mundo:
    """Un repositorio real, un taller falso y un Claude que sigue un guion."""

    def __init__(self, carpeta: Path) -> None:
        origen = carpeta / "origen"
        (origen / "src").mkdir(parents=True)
        (origen / "src/a.py").write_text("a = 1\n")
        (origen / "AGENTS.md").write_text("Regla: usa datos ficticios\n")
        orden_git = git(origen)
        for orden in (["init", "-qb", "main"], ["add", "-A"], ["commit", "-qm", "uno"]):
            subprocess.run([*orden_git, *orden], check=True)
        self.repo = RepositorioGit(carpeta / "copia.git", str(origen))
        self.repo.actualizar()
        self.talleres: list[TallerFalso] = []
        self.avisos: list[str] = []
        self.pedido = ""
        self.opciones = ClaudeAgentOptions()
        self.usos: list[tuple[str, dict[str, Any]]] = []
        self.dichos: list[tuple[bool, str]] = []
        self.fin = resultado(CODIGO)
        self.interrumpido = False
        self.ejecutor = EjecutorClaude({"a/b": self.repo}, self.abrir, SKILLS, None, self.conectar)
        self.encargo = Encargo(
            "HU-01",
            "a/b",
            "Buscar tareas",
            "el plan",
            "",
            1,
            avisar=self.avisos.append,
            archivos=("src/buscar.py", "tests/"),
            costo_restante=Decimal("1.50"),
            segundos_restantes=60,
        )

    def abrir(self, repo: str, arbol: Any) -> TallerFalso:
        assert repo == "a/b"
        self.talleres.append(TallerFalso(arbol))
        return self.talleres[-1]

    def conectar(self, opciones: ClaudeAgentOptions, herramientas: list[Any]) -> Any:
        self.opciones = opciones
        mundo = self
        por_nombre = {h.name: h for h in herramientas}

        class Falso:
            async def connect(self) -> None: ...
            async def disconnect(self) -> None: ...

            async def query(self, prompt: str) -> None:
                mundo.pedido = prompt

            async def interrupt(self) -> None:
                mundo.interrumpido = True

            async def receive_response(self) -> AsyncIterator[Any]:
                for nombre, argumentos in mundo.usos:
                    r = await por_nombre[nombre].handler(argumentos)
                    mundo.dichos.append((r["is_error"], r["content"][0]["text"]))
                yield mundo.fin

        return Falso()


@pytest.fixture
def mundo(tmp_path: Path) -> Mundo:
    return Mundo(tmp_path)


def test_el_plan_llega_completo(mundo: Mundo) -> None:
    mundo.fin = resultado(PLAN)
    entrega = mundo.ejecutor.planear(mundo.encargo)
    assert entrega.archivos == ("src/buscar.py", "tests/")
    assert entrega.contenido.index("¿Distingue") < entrega.contenido.index("Buscar_Encuentra")
    assert entrega.consumo.costo == Decimal("0.12")
    assert "usa datos ficticios" in mundo.pedido
    assert mundo.talleres[0].cerrado


def test_claude_no_tiene_herramientas_propias(mundo: Mundo) -> None:
    mundo.ejecutor.programar(mundo.encargo)
    o = mundo.opciones
    assert (o.tools, o.setting_sources, o.permission_mode) == ([], [], "dontAsk")
    assert o.strict_mcp_config
    assert o.max_budget_usd == 1.5
    assert "# Programador" in str(o.system_prompt)
    assert o.cwd and not Path(o.cwd).exists()
    assert o.env["PLATAFORMA_CLAVE"] == ""
    vigilar: Any = (o.hooks or {})["PreToolUse"][0].hooks[0]
    for nombre in ("Bash", "Write", "WebFetch", "mcp__otro__leer", "mcp__taller__nada"):
        r = asyncio.run(vigilar({"tool_name": nombre}, None, None))
        assert r["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert asyncio.run(vigilar({"tool_name": "mcp__taller__leer"}, None, None)) == {}


def test_solo_el_programador_puede_escribir() -> None:
    escriben = {a for a, h in HERRAMIENTAS.items() if {"escribir", "borrar"} & set(h)}
    assert escriben == {"programador"}
    assert "ejecutar" not in HERRAMIENTAS["planificador"] + HERRAMIENTAS["revisor"]


def test_los_archivos_cambiados_los_calcula_git(mundo: Mundo) -> None:
    mundo.usos = [
        ("escribir", {"ruta": "src/buscar.py", "contenido": "b\n"}),
        ("escribir", {"ruta": "src/pagos.py", "contenido": "malo"}),
        ("borrar", {"ruta": "src/a.py"}),
        ("leer", {"ruta": "src/a.py"}),
        ("leer", {"ruta": "../fuera"}),
    ]
    entrega = mundo.ejecutor.programar(mundo.encargo)
    assert entrega.archivos == ("src/buscar.py",)
    assert [e for e, _ in mundo.dichos] == [False, True, True, False, True]
    assert "fuera del plan" in mundo.dichos[1][1]
    assert mundo.dichos[3][1] == "1\ta = 1"
    assert mundo.repo.arbol(entrega.contenido)["src/buscar.py"].contenido == b"b\n"
    assert "Escribe src/buscar.py" in mundo.avisos
    assert "Se le negó cambiar src/pagos.py" in mundo.avisos


def test_un_comando_que_escribe_fuera_del_plan_se_nota(
    mundo: Mundo, monkeypatch: pytest.MonkeyPatch
) -> None:
    def ejecutar(self: TallerFalso, comando: str, segundos: int = 300) -> Resultado:
        self.archivos["AGENTS.md"] = Archivo(b"sin reglas")
        return Resultado(0, "")

    monkeypatch.setattr(TallerFalso, "ejecutar", ejecutar)
    mundo.usos = [("ejecutar", {"comando": "un script cualquiera"})]
    assert mundo.ejecutor.programar(mundo.encargo).archivos == ("AGENTS.md",)


def test_la_segunda_vuelta_parte_de_la_primera(mundo: Mundo) -> None:
    mundo.usos = [("escribir", {"ruta": "tests/t.py", "contenido": "1"})]
    mundo.ejecutor.programar(mundo.encargo)
    mundo.usos = [("escribir", {"ruta": "src/buscar.py", "contenido": "2"})]
    entrega = mundo.ejecutor.programar(replace(mundo.encargo, comentario="Falla 1 prueba"))
    assert set(entrega.archivos) == {"tests/t.py", "src/buscar.py"}
    assert "Falla 1 prueba" in mundo.pedido


def test_si_falla_leer_el_trabajo_tambien_se_cobra(
    mundo: Mundo, monkeypatch: pytest.MonkeyPatch
) -> None:
    def falla(_: TallerFalso) -> dict[str, Archivo]:
        raise TallerRoto("código 1")

    monkeypatch.setattr(TallerFalso, "arbol", falla)
    with pytest.raises(NoTermino, match="leer el trabajo") as fallo:
        mundo.ejecutor.programar(mundo.encargo)
    assert fallo.value.consumo.costo == Decimal("0.12")


@pytest.mark.parametrize("carpeta", [{}, {"carpeta": ""}, {"carpeta": '""'}, {"carpeta": "."}])
def test_listar_la_raiz_acepta_las_formas_que_usa_claude(
    mundo: Mundo, carpeta: dict[str, str]
) -> None:
    mundo.usos = [("listar", carpeta), ("listar", {"carpeta": "./src/"})]
    mundo.ejecutor.programar(mundo.encargo)
    assert mundo.avisos == ["Mira el proyecto", "Mira src"]
    assert mundo.talleres[0].comandos[0].startswith("find '.' ")


def test_un_enlace_simbolico_no_se_guarda(mundo: Mundo, monkeypatch: pytest.MonkeyPatch) -> None:
    enlace = {"tests/e": Archivo(b"/etc/hostname", ENLACE)}
    monkeypatch.setattr(TallerFalso, "arbol", lambda t: t.archivos | enlace)
    with pytest.raises(NoTermino, match="enlace") as fallo:
        mundo.ejecutor.programar(mundo.encargo)
    assert fallo.value.consumo.costo == Decimal("0.12")


def test_el_revisor_recibe_cambio_e_informes(mundo: Mundo) -> None:
    mundo.usos = [("escribir", {"ruta": "src/buscar.py", "contenido": "nuevo\n"})]
    commit = mundo.ejecutor.programar(mundo.encargo).contenido
    mundo.usos, mundo.fin = [], resultado(REVISION)
    informe = mundo.ejecutor.revisar(
        replace(mundo.encargo, informes=("pruebas: Pasan todas",)), commit
    )
    assert (informe.paso, informe.detalle) == (True, "integrar")
    assert "+nuevo" in mundo.pedido
    assert "Pasan todas" in mundo.pedido


def test_un_hallazgo_que_bloquea_manda_sobre_el_veredicto() -> None:
    hallazgo = {"gravedad": "bloquea", "lugar": "a.py", "que_pasa": "pierde datos"}
    sugerencia = hallazgo | {"gravedad": "sugerencia", "que_pasa": "otro nombre"}
    paso, detalle = respuestas.informe(REVISION | {"hallazgos": [sugerencia, hallazgo]})
    assert not paso
    assert detalle.index("pierde datos") < detalle.index("otro nombre")
    assert respuestas.informe(REVISION | {"hallazgos": [sugerencia]})[0]
    sin = {"criterio": "Guarda.", "veredicto": "sin evidencia", "como": "No hay prueba"}
    assert not respuestas.informe(REVISION | {"criterios": [sin]})[0]


def por_cancelacion(m: Mundo) -> Encargo:
    return replace(m.encargo, sigue=lambda: not (m.talleres and m.talleres[-1].comandos))


def por_tiempo(m: Mundo) -> Encargo:
    return replace(m.encargo, segundos_restantes=1)


@pytest.mark.parametrize(
    ("preparar", "motivo"),
    [(por_cancelacion, "la tarea cambió"), (por_tiempo, "límite de tiempo")],
)
def test_se_interrumpe_a_medio_trabajo_y_se_cobra(
    mundo: Mundo, preparar: Callable[[Mundo], Encargo], motivo: str
) -> None:
    mundo.usos = [("ejecutar", {"comando": "eterno"})]
    inicio = time.monotonic()
    with pytest.raises(NoTermino, match=motivo) as fallo:
        mundo.ejecutor.programar(preparar(mundo))
    assert time.monotonic() - inicio < 5
    assert mundo.interrumpido
    assert mundo.talleres[0].cerrado
    assert fallo.value.consumo.costo == Decimal("0.12")
    assert mundo.repo.ultima("HU-01") == mundo.repo.base("HU-01")


@pytest.mark.parametrize(
    ("fin", "motivo"),
    [
        (resultado(None, subtype="error_max_budget_usd", is_error=True), "límite de gasto"),
        (resultado(None, is_error=True, result="Not logged in · Please run /login"), "sesión"),
        (resultado(None, is_error=True, result="dato privado"), "error"),
    ],
)
def test_un_fallo_de_claude_se_explica_sin_copiar_su_mensaje(
    mundo: Mundo, fin: ResultMessage, motivo: str
) -> None:
    mundo.fin = fin
    with pytest.raises(NoTermino, match=motivo) as fallo:
        mundo.ejecutor.planear(mundo.encargo)
    assert "privado" not in fallo.value.motivo


@pytest.mark.parametrize("texto", ["x'; echo INYECTADO #", "$(echo INYECTADO)", "`id`", "'\"'"])
def test_el_texto_buscado_no_se_ejecuta(texto: str) -> None:
    assert shlex.split(claude._comillas(texto)) == [texto]


@pytest.mark.parametrize("agente", HERRAMIENTAS)
def test_la_skill_y_el_formato_piden_lo_mismo(agente: str) -> None:
    texto = (SKILLS / agente / "SKILL.md").read_text(encoding="utf-8")
    entrega = texto.split("## Entrega")[1].split("##")[0]
    esquema = respuestas.ESQUEMAS[agente]["properties"]
    assert re.findall(r"^- \*\*(\w+):\*\*", entrega, re.M) == list(esquema)
    if "hallazgos" in esquema:
        linea = next(x for x in entrega.splitlines() if "**hallazgos:**" in x)
        campos = esquema["hallazgos"]["items"]["properties"]
        assert re.findall(r"`(\w+)`", linea) == list(campos)


def test_una_salida_larga_se_puede_seguir_leyendo() -> None:
    assert claude._numerar(b"x\n" * 1000, 1).endswith("[faltan 200 líneas]")
    assert claude._numerar(b"x\n" * 1000, 801).startswith("801\t")


def test_quien_revisa_una_correccion_ve_que_cambio_desde_la_anterior(mundo: Mundo) -> None:
    mundo.usos = [("escribir", {"ruta": "tests/t.py", "contenido": "uno\n"})]
    primero = mundo.ejecutor.programar(mundo.encargo).contenido
    mundo.usos = [("escribir", {"ruta": "src/buscar.py", "contenido": "dos\n"})]
    segundo = mundo.ejecutor.programar(mundo.encargo).contenido
    mundo.usos, mundo.fin = [], resultado(REVISION)
    titulo = "# Lo que cambió desde la entrega anterior"
    mundo.ejecutor.revisar(mundo.encargo, primero)
    assert titulo not in mundo.pedido
    mundo.ejecutor.revisar(mundo.encargo, segundo)
    total, ultimo = mundo.pedido.split(titulo)
    assert "+uno" in total and "+dos" in total
    assert "+uno" not in ultimo and "+dos" in ultimo


def test_solo_quien_revisa_sabe_que_la_plataforma_ya_comprobo_el_commit(mundo: Mundo) -> None:
    commit = mundo.ejecutor.programar(mundo.encargo).contenido
    assert "ya comprobó" not in mundo.pedido
    mundo.fin = resultado(REVISION)
    mundo.ejecutor.revisar(mundo.encargo, commit)
    assert "ya comprobó" in mundo.pedido


def test_no_se_pierde_lo_que_cuentan_los_agentes(mundo: Mundo) -> None:
    mundo.fin = resultado(CODIGO | {"desvios": ["Usé otro puerto"], "notas": ["README viejo"]})
    nota = mundo.ejecutor.programar(mundo.encargo).nota
    assert "Usé otro puerto" in nota and "README viejo" in nota
    cumple = {"criterio": "Guarda", "veredicto": "cumple", "como": "Hice un alta y una lectura"}
    mundo.fin = resultado(REVISION | {"criterios": [cumple], "intentado": ["Dos altas a la vez"]})
    informe = mundo.ejecutor.probar(mundo.encargo, mundo.repo.base("HU-01"))
    assert "Hice un alta" in informe.evidencia and "Dos altas" in informe.evidencia
    assert "Hice un alta" not in informe.detalle
