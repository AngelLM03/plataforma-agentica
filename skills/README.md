# Skills de los agentes

Cada agente trabaja con una skill. La plataforma se la entrega completa al empezar; el agente no elige cuál usar ni puede cambiarla.

Una skill orienta. Lo que un agente no debe hacer nunca se impone en código o con permisos: ver [agentes](../docs/agentes.md).

## Plantilla

| Sección | Responde |
|---|---|
| Recibes | Con qué cuenta y qué no verá |
| Método | Pasos en orden, con cómo decidir en los casos dudosos |
| Límites | Lo que no hace y cuándo se detiene |
| Entrega | Los campos exactos de su respuesta |
| Terminaste cuando | Condiciones que se pueden comprobar |
| Ejemplo | Un resultado bueno y por qué lo es |

La cabecera lleva `name`, `description` y `version`. Menos de 900 palabras.

## Cómo se cambia una skill

1. Un fallo observado, guardado en [casos](casos.md): qué recibió, qué entregó y qué se esperaba.
2. El cambio más pequeño que lo corrige. Sube `version`.
3. Los casos anteriores se repiten. Si alguno empeora, no se integra.

No se agrega una instrucción «por si acaso»: cada línea compite por la atención del agente.
