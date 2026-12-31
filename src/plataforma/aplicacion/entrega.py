"""Lo que pasa con el código terminado: la persona lo lee y, si lo aprueba, sale como PR.

Aprobar y publicar son dos pasos. La decisión ya quedó guardada cuando se intenta abrir el PR, así
que un fallo de GitHub no la pierde y se puede reintentar.
"""

import re
from threading import Lock

from plataforma.dominio import Estado, ReglaIncumplida, Tarea

from .puertos import Bitacora, Cambios, Forja, NoPublicado, Publicaciones
from .servicio import ahora


class Entregador:
    def __init__(
        self,
        bitacora: Bitacora,
        publicaciones: Publicaciones,
        cambios: Cambios | None = None,
        forja: Forja | None = None,
    ) -> None:
        self._bitacora = bitacora
        self._publicaciones = publicaciones
        self._cambios = cambios
        self._forja = forja
        self._uno = Lock()

    @property
    def publica(self) -> bool:
        return self._forja is not None

    def cambio(self, id: str) -> str:
        """El código de la última entrega, comparado con `main`."""
        t = self._bitacora.leer(id)
        if not self._cambios or not t.commit:
            return ""
        return self._cambios.cambio(t.repo, t.codigo, t.commit)

    def abrir_pr(self, id: str) -> None:
        """Publica el commit aprobado. Repetirlo no abre otro PR."""
        if not self._forja:
            return
        with self._uno:
            t = self._bitacora.leer(id)
            if t.estado is not Estado.INTEGRADA or not t.commit:
                raise ReglaIncumplida("Solo se publica un cambio aprobado")
            self._avisar(t, "pr.inicio")
            historia = self._bitacora.leer_texto(t.historia)
            try:
                direccion = self._forja.abrir_pr(
                    t.repo, t.codigo, t.commit, _titulo(t, historia), _cuerpo(t)
                )
            except NoPublicado as error:
                self._avisar(t, "pr.fallo", motivo=str(error))
            except Exception as error:  # La decisión ya está guardada: el fallo solo se cuenta.
                self._avisar(t, "pr.fallo", motivo=type(error).__name__)
            else:
                self._avisar(t, "pr.abierto", direccion=direccion)

    def reintentar(self, id: str) -> None:
        """Solo si ya se había intentado: una tarea vieja pudo publicarse a mano."""
        if not self._forja:
            raise ReglaIncumplida("La plataforma no tiene una identidad en GitHub")
        numero, intentada = 0, False
        while avisos := self._publicaciones.desde(id, numero):
            numero = avisos[-1].numero
            intentada = intentada or any(a.tipo == "pr.inicio" for a in avisos)
        if not intentada:
            raise ReglaIncumplida("Esta tarea no se aprobó con publicación automática")
        self.abrir_pr(id)

    def _avisar(self, t: Tarea, tipo: str, **datos: str) -> None:
        self._publicaciones.publicar(t.id, tipo, ahora(), {"commit": t.commit or "", **datos})


def _titulo(t: Tarea, historia: str) -> str:
    """La primera línea de la historia. Sin `@`, que avisaría a alguien en GitHub."""
    primera = next((x for x in historia.splitlines() if x.strip(" #")), "")
    limpia = re.sub(r"\s+", " ", primera.strip(" #").replace("@", "")).strip()
    return (limpia if t.codigo in limpia else f"{t.codigo}: {limpia}")[:120]


def _cuerpo(t: Tarea) -> str:
    """Solo hechos que la plataforma comprobó: el PR es público y no lleva texto de agentes."""
    archivos = "\n".join(f"- `{a}`" for a in t.archivos)
    return f"""\
Cambio hecho por agentes y aprobado por una persona en la Sala.

- Tarea: `{t.codigo}`
- Versión aprobada: `{t.commit}`
- Pruebas, Seguridad y Revisor terminaron sin hallazgos que bloqueen esta versión.
- Verificaciones fallidas antes de llegar aquí: {t.fallos}

## Archivos permitidos por el plan aprobado

{archivos}

El plan y los informes completos están en la Sala. Falta que una persona integre este PR.
"""
