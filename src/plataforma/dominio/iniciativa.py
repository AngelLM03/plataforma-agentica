"""Una iniciativa es un producto con su propio repositorio, donde sí trabajan los agentes."""

import re
from dataclasses import dataclass

from .modelo import ReglaIncumplida

_ID = re.compile(r"[a-z0-9-]{1,30}")
_PARTE = r"(?!\.+(?:/|\Z))[A-Za-z0-9_.-]{1,100}"
_REPO = re.compile(f"{_PARTE}/{_PARTE}")
# Contiene los controles. Se compara solo el nombre para rechazar también las copias.
_PLATAFORMA = "plataforma-agentica"


@dataclass(frozen=True)
class Iniciativa:
    id: str
    nombre: str
    repo: str
    imagen: str = ""  # El contenedor donde se compila y prueba.

    def __post_init__(self) -> None:
        if not _ID.fullmatch(self.id):
            raise ReglaIncumplida("El identificador usa minúsculas, números y guiones, hasta 30")
        if not self.nombre.strip():
            raise ReglaIncumplida(f"La iniciativa {self.id} necesita nombre")
        if not _REPO.fullmatch(self.repo):
            raise ReglaIncumplida(f"El repositorio de {self.id} se escribe cuenta/nombre")
        if self.repo.split("/")[1].lower().removesuffix(".git") == _PLATAFORMA:
            raise ReglaIncumplida("Los agentes no trabajan en el repositorio de la plataforma")
