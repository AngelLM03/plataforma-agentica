"""Lo que cada agente debe responder y cómo se convierte en texto para la persona.

Los campos son los mismos que pide la sección «Entrega» de cada skill.
"""

from collections.abc import Mapping
from typing import Any

_TEXTO = {"type": "string"}
_LISTA = {"type": "array", "items": _TEXTO}


def _objeto(**campos: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": campos,
        "required": list(campos),
        "additionalProperties": False,
    }


def _lista(**campos: Any) -> dict[str, Any]:
    return {"type": "array", "items": _objeto(**campos)}


def _hallazgos(*campos: str) -> dict[str, Any]:
    gravedad = {"type": "string", "enum": ["bloquea", "sugerencia"]}
    return _lista(gravedad=gravedad, **dict.fromkeys(campos, _TEXTO))


ESQUEMAS: dict[str, dict[str, Any]] = {
    "planificador": _objeto(
        resultado=_TEXTO,
        criterios=_lista(criterio=_TEXTO, prueba=_TEXTO),
        pasos=_LISTA,
        archivos=_LISTA,
        riesgos=_LISTA,
        fuera=_LISTA,
        supuestos=_LISTA,
        dudas=_LISTA,
    ),
    "programador": _objeto(
        resumen=_TEXTO,
        evidencia=_lista(comando=_TEXTO, resultado=_TEXTO),
        desvios=_LISTA,
        sin_comprobar=_LISTA,
        notas=_LISTA,
    ),
    "pruebas": _objeto(
        paso={"type": "boolean"},
        criterios=_lista(
            criterio=_TEXTO,
            veredicto={"type": "string", "enum": ["cumple", "no cumple", "sin evidencia"]},
            como=_TEXTO,
        ),
        hallazgos=_hallazgos("lugar", "que_pasa", "como_reproducir", "se_esperaba"),
        intentado=_LISTA,
        sin_comprobar=_LISTA,
    ),
    "seguridad": _objeto(
        paso={"type": "boolean"},
        superficie=_LISTA,
        hallazgos=_hallazgos("lugar", "ataque", "impacto", "evidencia", "arreglo"),
        anteriores=_LISTA,
        sin_comprobar=_LISTA,
    ),
    "revisor": _objeto(
        paso={"type": "boolean"},
        recomendacion=_TEXTO,
        cumple=_LISTA,
        desvios=_LISTA,
        hallazgos=_hallazgos("lugar", "que_pasa", "por_que_importa", "propuesta"),
        para_la_persona=_TEXTO,
    ),
}


def plan(datos: Mapping[str, Any]) -> str:
    partes = [datos["resultado"]]
    criterios = [f"{c['criterio']} Prueba: {c['prueba']}" for c in datos["criterios"]]
    for titulo, lista in (
        ("Dudas", datos["dudas"]),
        ("Criterios", criterios),
        ("Pasos", datos["pasos"]),
        ("Riesgos", datos["riesgos"]),
        ("Fuera de alcance", datos["fuera"]),
        ("Supuestos", datos["supuestos"]),
    ):
        if lista:
            partes.append("\n".join([f"{titulo}:", *(f"- {x}" for x in lista)]))
    return "\n\n".join(partes)


def nota(datos: Mapping[str, Any]) -> str:
    """Lo que el Programador cuenta de su entrega."""
    lineas = [datos["resumen"]]
    for titulo, clave in (("Desvío", "desvios"), ("Nota", "notas")):
        lineas += [f"{titulo}: {x}" for x in datos[clave]]
    lineas += [f"Sin comprobar: {x}" for x in datos["sin_comprobar"]]
    return "\n".join(lineas)


def evidencia(datos: Mapping[str, Any]) -> str:
    """Lo que un agente sí comprobó. Le sirve al Revisor y alargaría la decisión de la persona."""
    cumplen = [c for c in datos.get("criterios", ()) if c["veredicto"] == "cumple"]
    lineas = [f"Cumple: {c['criterio']} {c['como']}" for c in cumplen]
    lineas += [f"Resistió: {x}" for x in datos.get("intentado", ())]
    lineas += [f"Superficie: {x}" for x in datos.get("superficie", ())]
    return "\n".join(lineas)


def informe(datos: Mapping[str, Any]) -> tuple[bool, str]:
    """El veredicto y lo que lo explica. Un hallazgo que bloquea manda sobre `paso`."""
    hallazgos = sorted(datos["hallazgos"], key=lambda h: h["gravedad"] != "bloquea")
    fallas = [c for c in datos.get("criterios", ()) if c["veredicto"] != "cumple"]
    paso = datos["paso"] and not fallas
    paso = paso and all(h["gravedad"] != "bloquea" for h in hallazgos)
    lineas = [datos[k] for k in ("recomendacion", "para_la_persona") if datos.get(k)]
    lineas += [f"{c['veredicto'].capitalize()}: {c['criterio']} {c['como']}" for c in fallas]
    for h in hallazgos:
        resto = " ".join(
            f"{k.replace('_', ' ')}: {v.rstrip('. ')}." for k, v in h.items() if k != "gravedad"
        )
        lineas.append(f"[{h['gravedad']}] {resto}")
    lineas += [f"Sin comprobar: {x}" for x in datos.get("sin_comprobar", ())]
    return paso, "\n".join(lineas) or ("Sin hallazgos" if paso else "No pasó, sin explicación")
