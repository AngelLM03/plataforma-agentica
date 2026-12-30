import { grabacion } from "./grabacion";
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
