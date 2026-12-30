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
- Un evento repetido no crea otra ejecución ni otro PR.
- Cada transición guarda quién, cuándo y por qué.

## Eventos

La Sala de agentes lee un contrato propio, no el formato interno de LangGraph. Así, la vista en vivo, la repetición de ejecuciones y las pruebas usan los mismos eventos. El esquema está en [eventos.md](eventos.md).

## Repositorios

| Repositorio | Contiene | Los agentes escriben |
|---|---|---|
| `plataforma-agentica` | Orquestador, skills, controles y front end | No |
| `LM-Dev` | Producto de prueba | Sí, en ramas y por PR |
