import { useEffect, useState } from "react";
import { leerCambio, type ArchivoCambiado } from "./leerCambio";
import { verCambio } from "./servidor";

const MAXIMO = 2000;
const ACCION = { nuevo: "Nuevo", borrado: "Borrado", cambiado: "Cambiado" };

/** El código de la versión que se va a decidir, un archivo a la vez. */
export function Cambio({ id, version }: { id: string; version: string }) {
  const [archivos, setArchivos] = useState<ArchivoCambiado[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let vigente = true;
    verCambio(id)
      .then((c) => {
        if (!vigente) return;
        if (c.commit === version) setArchivos(leerCambio(c.diferencia));
        else setError("El código cambió mientras lo abrías. Recarga la página.");
      })
      .catch(() => vigente && setError("No se pudo cargar el código. Recarga la página."));
    return () => {
      vigente = false;
    };
  }, [id, version]);
  if (error) return <p className="error">{error}</p>;
  if (!archivos) return <p>Cargando el código</p>;
  if (!archivos.length) return null;
  return (
    <div className="cambio">
      <h4>
        El código: {archivos.length} {archivos.length === 1 ? "archivo" : "archivos"}
      </h4>
      {archivos.map((a) => (
        <details key={a.ruta}>
          <summary>
            <span>{a.ruta}</span>
            <small>
              {ACCION[a.accion]}, +{a.mas} −{a.menos}
            </small>
          </summary>
          <pre tabIndex={0} aria-label={`Cambio en ${a.ruta}`}>
            {a.lineas.slice(0, MAXIMO).map((l, i) => (
              <span key={i} className={l.tipo}>
                {l.tipo === "mas" ? "+ " : l.tipo === "menos" ? "− " : l.tipo === "igual" ? "  " : ""}
                {l.texto}
                {"\n"}
              </span>
            ))}
            {a.lineas.length > MAXIMO && (
              <span className="corte">Se muestran {MAXIMO} de {a.lineas.length} líneas</span>
            )}
          </pre>
        </details>
      ))}
    </div>
  );
}
