# Gobierno de los agentes

Estado: propuesto. Integrar este documento lo acepta.

## Qué puede hacer un agente al inicio

| Tipo de tarea | Permitida | Riesgo |
|---|---|---|
| Error acotado que se puede reproducir | Sí | Bajo |
| Pruebas para código existente | Sí | Bajo |
| Documentación | Sí | Bajo |
| Historia pequeña con criterios comprobables | Sí | Medio |
| Actualización menor de una dependencia ya usada | Sí | Medio |
| Dependencia nueva o cambio de arquitectura | No, primero un ADR | Alto |
| Autenticación, permisos, secretos o flujos de CI | No | Alto |
| Datos reales, borrados o migraciones | No | Alto |
| Despliegues | No | Alto |

Una tarea de riesgo alto no se asigna a un agente. Si el riesgo crece a medio camino, el agente se detiene.

## Niveles de autonomía

| Nivel | Qué aprueba la persona | Cuándo se usa |
|---|---|---|
| 1 | Historia, plan y PR | Todo empieza aquí |
| 2 | Historia y PR | Solo riesgo bajo, cuando se gana |

**Subir a nivel 2:** 10 tareas seguidas del mismo tipo integradas, sin cambios importantes pedidos en el plan. Lo decide Ángel.

**Volver a nivel 1:** un error que llegó a `main`, un intento de salirse del alcance o un control que falló. Es inmediato.

En ningún nivel un agente integra o despliega.

## Las cuatro aprobaciones

| Aprobación | Qué se revisa | Si se rechaza |
|---|---|---|
| Historia | Objetivo, alcance y criterios | Vuelve a escribirse |
| Plan | Archivos, pruebas y riesgos | Vuelve al Planificador con el comentario |
| PR | Cambio exacto, pruebas y revisión | Vuelve al Programador con el comentario |
| Despliegue | Versión, forma de revertir y momento | No se publica |

El despliegue todavía no existe. Se define antes de publicar algo por primera vez.

Reglas para todas:

- Solo aprueba una persona.
- La aprobación vale para la versión exacta que se vio. Si cambia, se pide otra vez.
- **Sin respuesta no hay avance.** Nunca se aprueba por tiempo. Se envía un recordatorio a las 24 horas.
- Pedir cambios exige un comentario.

## Límites por tarea

| Límite | Valor inicial | Al llegar |
|---|---|---|
| Verificaciones fallidas | 3 | Se bloquea |
| Tiempo de trabajo de los agentes | 30 minutos | Se bloquea |
| Costo estimado | 2 USD | Se bloquea |

Son puntos de partida y se ajustan con datos de las primeras historias. Con el plan Pro, el costo es una estimación para comparar tareas, no un cobro.

Una tarea bloqueada solo la reanuda una persona. El tiempo que la persona tarda en decidir no cuenta.

## Botón de apagado

La persona puede cancelar una tarea en cualquier momento o detener todas. Cancelar corta la ejecución y conserva la rama y la bitácora para revisarlas.
