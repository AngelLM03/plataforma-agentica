"""Lista de iniciativas permitidas. Se lee al arrancar: cambiarla exige reiniciar."""

import tomllib
from pathlib import Path

from plataforma.aplicacion.puertos import NoExiste
from plataforma.dominio import Iniciativa, ReglaIncumplida

_CAMPOS = {"nombre", "repo"}


class IniciativasToml:
    def __init__(self, ruta: Path) -> None:
        self._lista: dict[str, Iniciativa] = {}
        repos: set[str] = set()
        for id, datos in tomllib.loads(ruta.read_text(encoding="utf-8")).items():
            if not isinstance(datos, dict) or datos.keys() != _CAMPOS:
                campos = _CAMPOS ^ set(datos if isinstance(datos, dict) else ())
                raise ReglaIncumplida(f"En {id} falta o sobra: {', '.join(sorted(campos))}")
            iniciativa = Iniciativa(id, str(datos["nombre"]), str(datos["repo"]))
            if iniciativa.repo.lower() in repos:
                raise ReglaIncumplida(f"Dos iniciativas usan {iniciativa.repo.lower()}")
            repos.add(iniciativa.repo.lower())
            self._lista[id] = iniciativa
        if not self._lista:
            raise ReglaIncumplida(f"No hay ninguna iniciativa en {ruta.name}")

    def todas(self) -> list[Iniciativa]:
        return list(self._lista.values())

    def buscar(self, id: str) -> Iniciativa:
        if id not in self._lista:
            raise NoExiste(f"No existe la iniciativa {id}")
        return self._lista[id]
