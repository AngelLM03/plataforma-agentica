# Riesgos y controles

Estado: propuesto. Integrar este documento lo acepta.

Dice qué puede salir mal cuando los agentes trabajen de verdad y qué lo impide. Un control solo cuenta si es código, permisos o aislamiento. Una instrucción en un prompt ayuda, pero no cuenta.

## Qué protegemos

1. Tus cuentas y claves: GitHub, Claude y la sala.
2. Tu computadora y tu red.
3. Este repositorio, porque contiene los controles.
4. El `main` de cada iniciativa.
5. Tu presupuesto y tu tiempo.

## De quién desconfiamos

| Origen | Trato |
|---|---|
| Tú, desde la sala y con la clave | Autorizado |
| Agentes | Capaces, pero se equivocan y se dejan convencer |
| Código, issues, dependencias y páginas | Datos, aunque estén en tu repositorio |
| Cuentas ajenas en GitHub | Sin permisos |

## Riesgos

| # | Qué puede pasar | Control | Estado |
|---|---|---|---|
| 1 | Un texto malicioso convence a un agente de hacer otra cosa | Contenedor sin secretos ni red abierta; el cambio se compara con el plan; lo apruebas tú | Parcial |
| 2 | El repositorio de trabajo trae configuración que relaja permisos o ejecuta comandos | El ejecutor no carga su configuración; solo usa la de la plataforma | Listo |
| 3 | Un agente cambia las reglas, la CI o sus propias skills | Ningún plan puede incluirlas; las skills viven aquí, donde no escriben | Listo |
| 4 | Un agente escribe en otro repositorio | Lista de iniciativas y GitHub App instalada solo en ellos | Se comprueba con `herramientas/conectar_github.py` |
| 5 | Una clave termina en el código, en un informe o en un mensaje de error | Los agentes no reciben claves; la de GitHub vive en tu carpeta de usuario y los permisos que da duran una hora; los errores publican solo su tipo; GitHub bloquea las que reconoce | Parcial |
| 6 | Una dependencia nueva ejecuta código al instalarse | El contenedor no tiene red: solo existen las que ya trae su imagen | Listo |
| 7 | Las pruebas ejecutan código del agente en tu computadora | Todo corre en un contenedor sin red, claves, privilegios ni acceso a tus carpetas | Listo; falta usarlo con agentes reales |
| 8 | Apruebas una cosa y se integra otra | La aprobación vale para una huella exacta. Al publicar se sube solo ese commit y se comprueba que el PR lo traiga | Listo hasta abrir el PR; al integrar, compara el commit |
| 9 | Un agente entra en un ciclo y gasta de más | Tope por tarea, tres fallos y cancelación | Listo; falta probar la interrupción con Claude real |
| 10 | Un tercero abre un issue o PR y arranca un agente | Nada externo inicia una ejecución; solo la sala. Una historia cargada desde una carpeta espera tu aprobación. Los flujos de GitHub solo leen, no usan claves y una prueba impide cambiarlo sin que se note | Listo; no se probó con una cuenta ajena real |
| 11 | Una página abierta en tu navegador da órdenes a la plataforma | Clave obligatoria, solo atiende en tu equipo y rechaza otros dominios | Listo |
| 12 | Aprobar se vuelve costumbre y dejas de leer | Planes cortos, archivos primero y hallazgos que bloquean por separado | Parcial |

## La identidad en GitHub

Es una GitHub App propia, instalada solo en los repositorios de `iniciativas.toml`. Puede subir ramas y abrir PR. No puede cambiar flujos de CI, ajustes ni secretos.

**GitHub no separa subir una rama de integrar:** el mismo permiso sirve para ambas cosas. Por eso cada iniciativa necesita una regla en `main` que reserve los cambios a la persona. `herramientas/conectar_github.py` avisa si falta.

## Reglas para el ejecutor real

Salen de cómo funciona Claude Agent SDK, según su [documentación de permisos](https://code.claude.com/docs/en/agent-sdk/permissions) consultada el 30 de diciembre de 2026.

1. **Quitar todas las herramientas propias de Claude** y darle solo las de la plataforma, que actúan dentro del contenedor (listo). Claude corre fuera, así que su sesión nunca está donde se ejecuta código.
2. **Negar en vez de preguntar** (`dontAsk`), y revisar cada llamada con un hook (listo).
3. **No cargar la configuración del repositorio de trabajo** ni la personal (listo). Por omisión se cargan sus permisos. Las reglas de su `AGENTS.md` se le pasan al agente como texto.
4. **No confiar en bloquear la escritura de un archivo.** Un script puede escribir donde la herramienta no. El límite real es el contenedor y revisar el cambio al final.
5. **Calcular los archivos cambiados con git, desde fuera del agente** (listo), contando cambios de nombre, permisos y enlaces simbólicos.
6. **Rechazar enlaces simbólicos y submódulos nuevos** (listo). Pueden apuntar fuera del repositorio.

## Antes de la primera ejecución real

| Condición | Contigo presente | Sin ti |
|---|---|---|
| Contenedor sin secretos ni tus carpetas (F2-5) | Necesario | Necesario |
| Reglas del ejecutor de arriba (N-16) | Necesario | Necesario |
| Tope de gasto e interrupción probados (N-5, F1-5) | Necesario | Necesario |
| Identidad propia en GitHub (F1-4, F2-4) | Puede esperar si el agente no sube nada | Necesario |
| CI obligatoria (F2-3) | Puede esperar | Necesario |
| Ataque simulado (F5-2) | Puede esperar | Necesario |

En la primera ejecución el agente trabaja sin acceso a GitHub: recibe una copia y entrega un cambio. Tú decides si se sube.

## Si algo sale mal

1. Cancela la tarea en la sala. Si no responde, cierra la plataforma.
2. Quita el repositorio de `iniciativas.toml` y retira el acceso de la GitHub App.
3. Cambia cualquier clave que haya podido verse.
4. Conserva la bitácora y la rama. Sirven para saber qué pasó.
5. Vuelve al nivel 1 de autonomía y agrega una prueba que habría detectado el problema.

Se revisa al conectar un ejecutor, agregar una iniciativa privada o después de un incidente.
