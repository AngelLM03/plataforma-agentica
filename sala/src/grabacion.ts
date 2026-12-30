import type { Aviso, Detalle } from "./eventos";
import crudo from "./grabacion.json?raw";

/** Una ejecución real de la plataforma con agentes simulados. */
export const grabacion = JSON.parse(crudo) as { avisos: Aviso[]; detalle: Detalle };
