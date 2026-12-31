# Plataforma agéntica

Plataforma personal para desarrollar software con agentes y supervisión humana. Un equipo de agentes planea, programa, prueba y revisa. Una persona aprueba cada paso importante y todo se puede ver en vivo.

> Estado: en construcción. El flujo completo funciona con un agente simulado. La sala de agentes muestra en vivo lo que hace cada uno y permite aprobar, pedir cambios o cancelar. Todavía no usa modelos ni escribe en GitHub.

## Cómo funciona

```mermaid
flowchart LR
  T[Tarea] --> P[Planificador]
  P --> A1{Persona aprueba el plan}
  A1 -- pide cambios --> P
  A1 -- aprueba --> C[Programador]
  C --> Q[Pruebas]
  C --> S[Seguridad]
  Q -- falla --> C
  Q --> R[Revisor]
  S --> R
  R --> A2{Persona aprueba el PR}
  A2 -- pide cambios --> C
  A2 -- integra --> M[main]
```

## Principios

1. **Las aprobaciones se imponen en código.** Un prompt orienta, pero no es un control.
2. **Un agente no cambia las reglas que lo controlan.** Por eso los agentes trabajan en otro repositorio.
3. **Permiso mínimo.** Un agente no integra, no despliega y no ve secretos que no necesita.
4. **Todo deja rastro.** Cada ejecución liga tarea, plan, cambios, pruebas, costo y quién decidió.
5. **La autonomía se gana con datos.** Se empieza con el nivel más bajo.

## Documentos

- [Arquitectura](docs/arquitectura.md)
- [Gobierno: qué pueden hacer los agentes y quién aprueba](docs/gobierno.md)
- [El equipo de agentes: qué hace cada uno y sus límites](docs/agentes.md)
- [Riesgos y controles](docs/riesgos.md)
- [Contrato de eventos en vivo](docs/eventos.md)
- [ADR-001: motor de los agentes y dónde corren](docs/adr/0001-motor-y-ejecucion.md)
- [Reglas para contribuir y para agentes](AGENTS.md)
- [Skills: cómo trabaja cada agente](skills/README.md)

## Desarrollo

Requiere Python 3.12 o posterior y pip 25.1 o posterior. La pantalla requiere Node 22.

```bash
python -m venv .venv
source .venv/bin/activate   # en Windows: .venv\Scripts\activate
python -m pip install -e . --group dev
pytest
```

Las pruebas del contenedor se omiten salvo que haya Docker y definas `PLATAFORMA_IMAGEN_PRUEBA` con una imagen ya descargada, por ejemplo `python:3.13-slim`.

Compila la pantalla una vez y arranca la plataforma con el agente simulado:

```bash
cd sala && npm ci && npm test && npm run build && cd ..
python -m plataforma
```

Al iniciar muestra una dirección con una clave nueva; ábrela en el navegador. Quien llame a la API sin la pantalla envía la clave en `Authorization: Bearer <clave>`. Para usar siempre la misma, define `PLATAFORMA_CLAVE`. Los datos se guardan en `.datos/`.

## Agentes reales

Por omisión trabaja un agente simulado, sin costo. Para usar Claude hacen falta Docker, git y una sesión iniciada en Claude Code en esta computadora:

```bash
python -m pip install -e ".[claude]"
docker build -t taller-dotnet10 talleres/dotnet10
PLATAFORMA_EJECUTOR=claude python -m plataforma
```

En PowerShell, primero `$env:PLATAFORMA_EJECUTOR = "claude"` y después `python -m plataforma`. Con `PLATAFORMA_MODELO` se elige el modelo. Consume tu plan de Claude, y el costo que muestra la sala es una estimación. Nada se sube a GitHub: cada entrega queda en `.datos/repos/`, en la rama `agente/<tarea>`.

Para el uso diario basta un comando. Enciende Docker, abre el navegador con la clave puesta y carga las historias `.md` de una carpeta, que esperan tu aprobación:

```bash
python herramientas/abrir.py CARPETA_DE_HISTORIAS --entregas CARPETA_DE_INFORMES
```

Para que los agentes tengan su propia identidad en GitHub, sin usar tu cuenta:

```bash
python -m pip install -e ".[github]"
python herramientas/conectar_github.py
```

Con la identidad creada, aprobar un cambio en la sala sube ese commit exacto y abre su PR. Integrarlo sigue siendo tuyo.

Dos programas ayudan a revisar una computadora nueva y dejan un registro en la ruta que les des:

```bash
python herramientas/comprobar.py registro.txt     # sin costo
python herramientas/prueba_real.py registro.txt   # cuatro llamadas pequeñas a Claude
```

Los agentes solo trabajan en los repositorios de `iniciativas.toml`. Para usar una lista privada, define `PLATAFORMA_INICIATIVAS` con la ruta de otro archivo.
