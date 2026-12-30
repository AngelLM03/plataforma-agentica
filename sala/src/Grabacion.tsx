import { grabacion } from "./ejecucionGrabada";
import { Sala } from "./Sala";

export function Grabacion() {
  return (
    <Sala
      vivo={false}
      avisos={grabacion.avisos}
      detalle={grabacion.detalle}
      titulo="Crear y consultar una tarea"
      nota="HU-01. Ejecución grabada de la plataforma, con agentes simulados."
    />
  );
}
