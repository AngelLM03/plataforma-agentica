# ADR-001: motor de los agentes y dónde corren

- Estado: **propuesto**
- Fecha: 30 de diciembre de 2026
- Decide: Ángel

## Contexto

Es un proyecto personal que mantiene una sola persona. Necesita:

- varios agentes con funciones distintas y pasos en paralelo;
- pausas de aprobación que sobrevivan a un reinicio;
- ver a los agentes en vivo y repetir ejecuciones pasadas;
- límites de costo y permisos que no dependan de un prompt;
- poder cambiar de modelo o proveedor sin rehacer todo.

## Decisión

1. **LangGraph en Python coordina.** Lleva el flujo, las pausas y la reanudación. Se usa la biblioteca de código abierto, sin servicio administrado.
2. **Claude Agent SDK programa.** Es el primer ejecutor, detrás de un puerto propio. También habrá un ejecutor simulado para pruebas y demostraciones.
3. **El dominio decide.** Los estados, las aprobaciones y los límites son código propio y probado. LangGraph y el SDK son adaptadores.
4. **Primero corre en local, dentro de un contenedor temporal por tarea.** Mover la ejecución a la nube requiere otro ADR.
5. **GitHub es el único punto de entrega.** El agente entrega una rama y un PR. Una persona integra.
6. **El agente tendrá una GitHub App propia** con acceso solo a `LM-Dev`.

## Por qué

- LangGraph pausa el grafo, guarda el estado y reanuda con la decisión de la persona ([documentación](https://docs.langchain.com/oss/javascript/langchain/frontend/human-in-the-loop)).
- El SDK de Claude evalúa hooks antes que cualquier otra regla, y un hook puede bloquear una herramienta aunque el modo permita todo ([permisos](https://code.claude.com/docs/en/agent-sdk/permissions)). También admite tope de turnos y de gasto.
- La GitHub App oficial de Claude incluye permisos que aquí no hacen falta, como escribir flujos de Actions, y no se puede aceptar solo una parte ([detalle](https://code.claude.com/docs/en/github-actions)). Una app propia sí se limita a contenido, issues y PRs.

## Alternativas

| Opción | A favor | En contra |
|---|---|---|
| Solo Claude Code en GitHub Actions | Lo más rápido de poner en marcha | El flujo de aprobaciones y la vista en vivo quedan limitados |
| GitHub Agent HQ | Varios agentes y vista integrada | Menos control sobre estados, límites y diseño |
| Máquina de estados propia, sin LangGraph | Menos dependencias | Hay que construir la persistencia, el paralelismo y la reanudación |
| Codex como ejecutor | Alternativa real a Claude | Ninguna descalifica: puede ser un segundo adaptador |

## Consecuencias

**Buenas:** el motor se puede reemplazar, las reglas se prueban sin gastar en modelos y el front end avanza con ejecuciones simuladas.

**Malas:** hay más piezas que con una sola acción de GitHub, y se mantienen dos lenguajes, Python y TypeScript.

**Riesgos por vigilar**

- **Repositorio público.** Cualquiera puede abrir un issue o un PR. Nada de eso inicia una ejecución ni recibe secretos.
- **Identidad compartida.** Mientras el agente use la cuenta de Ángel, GitHub no distingue quién hizo cada cambio. Hay que resolverlo antes de automatizar.
- **Dependencia innecesaria.** Tras cinco historias se revisa si LangGraph aporta más de lo que cuesta. Si no, se cambia el adaptador.

## Pendiente de decidir

- **Pago.** El SDK acepta clave de API o la suscripción de Claude. Las reglas de cobro cambiaron durante 2026, así que se confirman en la [página oficial](https://support.claude.com/en/articles/15036540) antes de la primera ejecución.
- **Presupuesto mensual** y tope por ejecución.
- **Licencia del repositorio.** Sin licencia, el código es visible, pero nadie tiene permiso de reutilizarlo.
