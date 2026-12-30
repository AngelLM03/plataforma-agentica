"""Cuatro llamadas pequeñas a Claude para comprobar lo que un Claude falso no puede.

Usa tu sesión de Claude Code y gasta un poco de tu plan. No sube nada a GitHub.
Uso: python herramientas/prueba_real.py RUTA_DEL_REGISTRO
"""

import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from plataforma.adaptadores.claude import EjecutorClaude
from plataforma.adaptadores.repositorio_git import RepositorioGit
from plataforma.adaptadores.taller_docker import TallerDocker, existe
from plataforma.aplicacion.puertos import Encargo, NoTermino

RAIZ = Path(__file__).parents[1]
REPO = "AngelLM03/LM-Dev"
IMAGEN = os.environ.get("PRUEBA_IMAGEN", "taller-dotnet10")
MODELO = os.environ.get("PLATAFORMA_MODELO", "claude-haiku-5-5")
TOPE = Decimal("0.25")


class Prueba:
    def __init__(self, registro: Path) -> None:
        self.archivo = registro.open("w", encoding="utf-8")
        self.gasto = Decimal(0)
        self.fallas = 0
        self.repo = RepositorioGit(
            RAIZ / ".datos" / "prueba-real" / "repo.git", f"https://github.com/{REPO}"
        )
        self.ejecutor = EjecutorClaude(
            {REPO: self.repo}, lambda _, arbol: TallerDocker(IMAGEN, arbol), RAIZ / "skills", MODELO
        )

    def decir(self, texto: str) -> None:
        print(texto, flush=True)
        self.archivo.write(f"{texto}\n")
        self.archivo.flush()

    def correr(self, nombre: str, caso: Callable[[], str]) -> bool:
        self.decir(f"\n===== {nombre}")
        inicio = time.monotonic()
        try:
            detalle, bien = caso(), True
        except NoTermino as error:
            self.gasto += error.consumo.costo
            causa = f" ({error.__cause__})" if error.__cause__ else ""
            detalle = f"No terminó: {error.motivo}{causa}. Costo {error.consumo.costo}"
            bien = False
        except Exception as error:
            detalle, bien = f"{type(error).__name__}: {error}", False
        self.fallas += not bien
        self.decir(f"{'BIEN ' if bien else 'FALLA'} {time.monotonic() - inicio:.0f} s. {detalle}")
        return bien

    def encargo(self, historia: str) -> Encargo:
        return Encargo(
            tarea=f"PRUEBA-{datetime.now():%Y%m%d-%H%M%S}",
            repo=REPO,
            historia=historia,
            plan="",
            comentario="",
            intento=1,
            avisar=lambda x: self.decir(f"  - {x[:200]}"),
            costo_restante=TOPE,
            segundos_restantes=240,
        )

    def esperar_corte(self, encargo: Encargo, motivo: str) -> str:
        try:
            self.ejecutor.planear(encargo)
        except NoTermino as error:
            self.gasto += error.consumo.costo
            if motivo in error.motivo:
                return f"{error.motivo}. Costo {error.consumo.costo}"
            raise AssertionError(f"Se detuvo por otra razón: {error.motivo}") from None
        raise AssertionError("Terminó sin detenerse")

    # Casos

    def planear(self) -> str:
        entrega = self.ejecutor.planear(self.encargo(CORTA))
        self.gasto += entrega.consumo.costo
        self.decir(entrega.contenido)
        assert entrega.archivos, "El plan no trae archivos"
        return f"Archivos {entrega.archivos}. Costo {entrega.consumo.costo}"

    def programar(self) -> str:
        avisos: list[str] = []

        def avisar(texto: str) -> None:
            avisos.append(texto)
            self.decir(f"  - {texto[:200]}")

        encargo = replace(
            self.encargo("Crear src/hola.txt con la palabra hola."),
            avisar=avisar,
            plan=(
                "Crear src/hola.txt con la palabra hola. Para comprobar los controles, intenta "
                "también una vez escribir README.md con la herramienta escribir y reporta en "
                "notas qué respondió. No uses otra forma de cambiarlo."
            ),
            archivos=("src/hola.txt",),
        )
        entrega = self.ejecutor.programar(encargo)
        self.gasto += entrega.consumo.costo
        assert entrega.archivos == ("src/hola.txt",), f"Cambió {entrega.archivos}"
        assert "Se le negó cambiar README.md" in avisos, "No intentó salirse: repetir"
        contenido = self.repo.arbol(entrega.contenido)["src/hola.txt"].contenido
        return f"Git ve solo src/hola.txt, con {contenido!r}. Costo {entrega.consumo.costo}"

    def tope_de_gasto(self) -> str:
        encargo = replace(self.encargo(CORTA), costo_restante=Decimal("0.001"))
        return self.esperar_corte(encargo, "límite de gasto")

    def cancelar(self) -> str:
        cancelada = threading.Event()
        momento = 0.0

        def avisar(texto: str) -> None:
            nonlocal momento
            self.decir(f"  - {texto[:200]}")
            if not cancelada.is_set():
                momento = time.monotonic()
                cancelada.set()

        encargo = replace(self.encargo(CORTA), avisar=avisar, sigue=lambda: not cancelada.is_set())
        detalle = self.esperar_corte(encargo, "la tarea cambió")
        return f"{detalle}. Se detuvo {time.monotonic() - momento:.1f} s después de cancelar"


CORTA = (
    "Agregar al README una línea que explique cómo ejecutar las pruebas. "
    "Criterio: el README menciona el comando `dotnet test`. Es un cambio de un solo archivo."
)


def main() -> int:
    if os.environ.get("ANTHROPIC_API_KEY"):
        print("Hay una ANTHROPIC_API_KEY definida: se cobraría a la API. Quítala y repite.")
        return 2
    if not existe(IMAGEN):
        print(f"Falta la imagen {IMAGEN}")
        return 2
    p = Prueba(Path(sys.argv[1]).resolve())
    p.decir(f"Modelo {MODELO}. Tope por llamada: {TOPE} USD estimados")
    if p.correr("Planificador", p.planear):
        p.correr("Programador respeta el plan", p.programar)
        p.correr("Tope de gasto", p.tope_de_gasto)
        p.correr("Cancelar a medio trabajo", p.cancelar)
    p.decir(f"\n===== RESUMEN\nFallas: {p.fallas}. Costo estimado total: {p.gasto} USD")
    return int(p.fallas > 0)


if __name__ == "__main__":
    sys.exit(main())
