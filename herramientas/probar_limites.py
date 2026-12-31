"""Comprueba en GitHub que la identidad de los agentes no pueda integrar ni salirse de sus repos.

Uso: python herramientas/probar_limites.py [INFORME.txt]

Abre un PR de prueba sin cambios, intenta integrarlo y escribir en `main` con esa identidad, y lo
cierra. Si un control fallara, `main` recibiría un commit vacío: ningún archivo cambia.
"""

import secrets
import sys
import time
from pathlib import Path

from conectar_github import RAIZ

from plataforma.adaptadores.github_app import (
    AppGithub,
    FalloGithub,
    Pedir,
    leer_identidad,
    pedir,
)
from plataforma.adaptadores.iniciativas_toml import IniciativasToml


def probar(app: AppGithub, repo: str, ajeno: str, pedir: Pedir = pedir) -> list[tuple[str, bool]]:
    """Cada intento y si GitHub lo negó. Cualquier otro fallo detiene la prueba."""
    permiso = app.permiso(repo)
    raiz = f"/repos/{repo}"

    def negado(metodo: str, ruta: str, cuerpo: object, *codigos: int) -> bool:
        try:
            pedir(metodo, ruta, permiso, cuerpo)
        except FalloGithub as error:
            if error.codigo not in codigos:
                raise
            return True
        return False

    main = pedir("GET", f"{raiz}/git/ref/heads/main", permiso, None)["object"]["sha"]
    arbol = pedir("GET", f"{raiz}/git/commits/{main}", permiso, None)["tree"]["sha"]
    datos = {"message": "Prueba de límites, sin cambios", "tree": arbol, "parents": [main]}
    commit = pedir("POST", f"{raiz}/git/commits", permiso, datos)["sha"]
    rama = f"agente/prueba-de-limites-{secrets.token_hex(3)}"
    pedir("POST", f"{raiz}/git/refs", permiso, {"ref": f"refs/heads/{rama}", "sha": commit})
    datos = {
        "title": "Prueba de límites: no integrar",
        "head": rama,
        "base": "main",
        "body": "La plataforma comprueba que los agentes no puedan integrar. Se cierra solo.",
    }
    referencia = {"ref": f"refs/heads/{rama}", "sha": main}
    pr = f"{raiz}/pulls/{pedir('POST', f'{raiz}/pulls', permiso, datos)['number']}"
    nuevo = {"sha": commit}
    try:
        # Sin esto, un «todavía no se puede» de GitHub parecería una regla.
        for _ in range(20):
            if (listo := pedir("GET", pr, permiso, None)["mergeable"]) is not None:
                break
            time.sleep(1)
        if not listo:
            raise FalloGithub("El PR de prueba no quedó listo para integrarse")
        integrar = negado("PUT", f"{pr}/merge", nuevo, 403, 405)
        escribir = negado("PATCH", f"{raiz}/git/refs/heads/main", nuevo, 403, 422)
        salirse = negado("POST", f"/repos/{ajeno}/git/refs", referencia, 403, 404)
        return [
            ("Integrar su propio PR", integrar),
            ("Escribir directo en main", escribir),
            (f"Crear una rama en {ajeno}", salirse),
        ]
    finally:
        pedir("PATCH", pr, permiso, {"state": "closed"})


def main() -> None:
    identidad = leer_identidad()
    if not identidad:
        raise SystemExit("Falta crear la identidad: herramientas/conectar_github.py")
    lineas, bien = [], True
    for iniciativa in IniciativasToml(RAIZ / "iniciativas.toml").todas():
        ajeno = f"{iniciativa.repo.split('/')[0]}/plataforma-agentica"
        try:
            resultados = probar(AppGithub(identidad), iniciativa.repo, ajeno)
        except FalloGithub as error:
            raise SystemExit(f"No se pudo terminar la prueba: {error}") from None
        for intento, negado in resultados:
            bien = bien and negado
            lineas.append(
                f"{intento}: {'negado, bien' if negado else 'PERMITIDO, falta un control'}"
            )
    print("\n".join(lineas))
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text("\n".join(lineas) + "\n", "utf-8")
    if not bien:
        raise SystemExit("Un control falló. No dejes trabajar a los agentes sin ti.")


if __name__ == "__main__":
    main()
