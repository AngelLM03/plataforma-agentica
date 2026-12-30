"""El plan dice qué archivos puede cambiar el Programador. Eso se aprueba junto con el texto."""

import re
from dataclasses import dataclass

# Son los controles de cada repositorio: ningún plan los abre, en ninguna carpeta.
_CONTROLES = frozenset(
    {
        ".claude",
        ".git",
        ".gitattributes",
        ".github",
        ".gitmodules",
        ".mcp.json",
        "agents.md",
        "claude.md",
        "claude.local.md",
        "codeowners",
    }
)
_RARO = re.compile(r"[\\:]")


@dataclass(frozen=True)
class Plan:
    """`archivos` lleva rutas exactas o carpetas terminadas en `/`."""

    texto: str
    archivos: tuple[str, ...]

    @property
    def completo(self) -> str:
        """Lo que la persona lee y aprueba. La lista va primero: el agente no puede fingirla."""
        lista = "\n".join(f"- {a}" for a in self.archivos)
        return f"Archivos que puede cambiar:\n{lista}\n\n{self.texto}"

    def rechazo(self) -> str:
        """Por qué no se acepta el plan, o vacío si está bien."""
        if not self.texto.strip():
            return "El plan está vacío"
        if not self.archivos:
            return "El plan no dice qué archivos puede cambiar"
        return _describir("No se pueden cambiar", [a for a in self.archivos if not permitido(a)])


def permitido(ruta: str) -> bool:
    """Una ruta normal, dentro del repositorio y que no toca sus controles."""
    partes = ruta.removesuffix("/").split("/")
    return (
        ruta.isprintable()  # Sin saltos ni marcas invisibles que cambien lo que se lee.
        and not _RARO.search(ruta)
        and all(p not in ("", ".", "..") for p in partes)
        # Windows ignora espacios y puntos al final, así que «AGENTS.md.» sería el mismo archivo.
        and not any(p.rstrip(" .").lower() in _CONTROLES for p in partes)
    )


def rechazo_de_cambio(cambiados: tuple[str, ...], plan: tuple[str, ...]) -> str:
    """Por qué no se acepta un cambio, o vacío si respeta el plan."""
    if not cambiados:
        return "La entrega no cambia ningún archivo"
    fuera = [c for c in cambiados if not (permitido(c) and any(_cubre(p, c) for p in plan))]
    return _describir("Cambió archivos fuera del plan", fuera)


def _cubre(permiso: str, ruta: str) -> bool:
    return ruta == permiso or (permiso.endswith("/") and ruta.startswith(permiso))


def _describir(problema: str, rutas: list[str]) -> str:
    if not rutas:
        return ""
    resto = f" y {len(rutas) - 5} más" if len(rutas) > 5 else ""
    return f"{problema}: {', '.join(repr(r[:200]) for r in rutas[:5])}{resto}"
