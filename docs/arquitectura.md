# Arquitectura

Estado: aceptada con el [ADR-001](adr/0001-motor-y-ejecucion.md). Falta comprobarla con una prueba pequeña.

## Componentes

```mermaid
flowchart TB
  UI[Sala de agentes<br/>React y React Flow] <--> API[API]
  API --> APP[Casos de uso]
  APP --> DOM[Dominio<br/>estados, aprobaciones, límites]
  APP --> PO[[Puerto: orquestador]]
  APP --> PE[[Puerto: ejecutor]]
  APP --> PR[[Puerto: repositorio]]
  APP --> PT[[Puerto: eventos]]
  PO -.-> LG[LangGraph]
  PE -.-> CC[Claude Agent SDK]
  PE -.-> SIM[Ejecutor simulado]
  PR -.-> GH[GitHub]
  PT -.-> DB[(Bitácora)]
```

Las líneas punteadas son adaptadores. Se pueden cambiar sin tocar el dominio.

## Estados de una tarea

```mermaid
stateDiagram-v2
  [*] --> Lista
  Lista --> Planeando
  Planeando --> PlanPorAprobar
  PlanPorAprobar --> Planeando: pide cambios
  PlanPorAprobar --> Programando: aprueba
  Planeando --> Planeando: plan rechazado
  Programando --> Programando: entrega rechazada
  Programando --> Verificando
  Verificando --> Programando: falla y quedan intentos
  Verificando --> Bloqueada: sin intentos
  Verificando --> PRPorAprobar: pasa
  PRPorAprobar --> Programando: pide cambios
  PRPorAprobar --> Integrada: la persona integra
  Bloqueada --> Planeando: la persona reanuda
```

Desde cualquier estado activo, la persona puede cancelar. Llegar a un límite de costo, tiempo o intentos lleva a Bloqueada.

## Reglas que impone el dominio

- Una aprobación se liga a la huella exacta de lo aprobado. Si el plan o el commit cambian, deja de valer.
- Solo una persona aprueba. Una identidad de agente se rechaza.
- El plan incluye los archivos que se pueden cambiar. La persona los aprueba junto con el texto.
- Una entrega fuera de esa lista se rechaza, cuenta como fallo y vuelve al agente con la razón.
- Ningún plan puede tocar `.github/`, `.claude/`, `AGENTS.md`, `CLAUDE.md` ni otros controles del repositorio.
- Un evento repetido no crea otra ejecución ni otro PR.
- Cada transición guarda quién, cuándo y por qué.

## Eventos

La Sala de agentes lee un contrato propio, no el formato interno de LangGraph. Así, la vista en vivo, la repetición de ejecuciones y las pruebas usan los mismos eventos. El esquema está en [eventos.md](eventos.md).

## Repositorios

| Repositorio | Contiene | Los agentes escriben |
|---|---|---|
| `plataforma-agentica` | Orquestador, skills, controles y sala | No |
| `LM-Dev` | Iniciativa de prueba | Sí, en ramas y por PR |
| Uno por cada iniciativa nueva | Solo el código de ese producto | Sí, en ramas y por PR |

Las iniciativas permitidas están en `iniciativas.toml` y se agregan por PR. Las reglas:

- Cada tarea queda ligada a una iniciativa y a su repositorio al crearse. Eso ya no cambia.
- Dos iniciativas no comparten repositorio, y cada una numera sus propias historias.
- `plataforma-agentica` y sus copias se rechazan siempre.
- Si un repositorio sale de la lista, nadie vuelve a trabajar en él tras reiniciar. La persona todavía puede cancelar sus tareas.

Esto decide a dónde se manda a un agente. Impedir por medios técnicos que escriba en otro lado depende de los permisos de su identidad en GitHub, que todavía no existe.
