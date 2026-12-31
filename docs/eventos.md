# Contrato de eventos, versión 1

Es lo que leen las pantallas. No depende de LangGraph ni del modelo que se use.

`GET /api/tareas/{id}/eventos` transmite avisos con *server-sent events*. Cada aviso trae:

```json
{
  "v": 1,
  "numero": 12,
  "tarea": "lm-dev.HU-01",
  "tipo": "agente.nota",
  "momento": "2026-12-30T20:30:00+00:00",
  "datos": { "agente": "pruebas", "ejecucion": "9f…", "texto": "Ejecuta las pruebas" }
}
```

Mientras no hay avisos, la plataforma envía una señal cada 5 segundos. Si pasan 12 sin ninguna, la pantalla se declara sin conexión y vuelve a intentar.

`numero` siempre crece, pero puede tener saltos. Para reconectar sin perder ni repetir avisos, envía el último recibido en `Last-Event-ID`. Como todo queda guardado, leer desde 0 repite la ejecución completa.

## Actividad de un agente

| Tipo | Datos |
|---|---|
| `agente.inicio` | `agente`, `ejecucion` |
| `agente.nota` | Además, `texto`: qué hace en ese momento, hasta 500 caracteres |
| `agente.fin` | Además, `resultado` (`bien`, `con_hallazgos`, `error` o `interrumpido`), `detalle`, `segundos`, `costo` |

`ejecucion` une los avisos de un mismo trabajo. Si el proceso se cierra de golpe, puede faltar `agente.fin`. Un `error` publica solo su tipo, nunca el mensaje.

## Cambios de la tarea

El tipo es `tarea.` más el evento del dominio, por ejemplo `tarea.plan_entregado`. Los datos describen cómo quedó la tarea: `estado`, `plan`, `commit`, `costo`, `segundos`, `fallos`, `clase_actor` y `actor`. Según el evento, también `comentario`, `detalle`, `motivo` o `paso`. `tarea.creada` incluye `iniciativa` y `repo`.

`tarea.entrega_rechazada` indica que un agente entregó algo que las reglas no aceptan. `actor` dice cuál y `detalle` la razón.

La actividad es informativa. Solo los cambios de la tarea dicen qué está aprobado.

## Publicación del cambio

| Tipo | Datos |
|---|---|
| `pr.inicio` | `commit` |
| `pr.abierto` | Además, `direccion` del PR en GitHub |
| `pr.fallo` | Además, `motivo`. La aprobación sigue guardada y se puede reintentar |

## Reglas para quien lee

- Ignora los tipos y campos que no conozcas. Agregar no cambia la versión; quitar o cambiar un significado, sí.
- Muestra los textos como texto, nunca como HTML: los escribe un agente.
- Todos los valores de `datos` son texto, también los números.
