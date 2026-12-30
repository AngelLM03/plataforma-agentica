import { memo } from "react";
import { AGENTES } from "./eventos";
import { NOMBRE, reloj, type Vista } from "./vista";

type Props = { completa: Vista; t: number; total: number; mover(t: number): void };

export const Linea = memo(({ completa, t, total, mover }: Props) => {
  const pct = (x: number) => `${total ? (Math.min(x, total) / total) * 100 : 0}%`;
  return (
    <div className="linea">
      <input
        type="range"
        min={0}
        max={Math.max(1, Math.round(total))}
        value={Math.round(t)}
        aria-label="Momento de la ejecución"
        aria-valuetext={reloj(t)}
        onChange={(e) => mover(Number(e.target.value))}
      />
      {AGENTES.map((a) => (
        <div className="carril" key={a}>
          <span>{NOMBRE[a]}</span>
          <div className="pista">
            {completa.trabajos
              .filter((x) => x.agente === a)
              .map((x) => {
                const fin = x.fin ?? total;
                const hecho = fin > x.inicio ? Math.min(1, Math.max(0, (t - x.inicio) / (fin - x.inicio))) : 1;
                return (
                  <i
                    key={x.id}
                    className={x.resultado && x.resultado !== "bien" ? "mal" : ""}
                    style={{ left: pct(x.inicio), width: `max(3px, ${pct(fin - x.inicio)})` }}
                  >
                    <b style={{ transform: `scaleX(${hecho})` }} />
                  </i>
                );
              })}
          </div>
        </div>
      ))}
    </div>
  );
});
