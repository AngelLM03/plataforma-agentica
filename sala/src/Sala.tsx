import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Aviso, Detalle } from "./eventos";
import { Grafo } from "./Grafo";
import { Linea } from "./Linea";
import { Panel } from "./Panel";
import type { Orden } from "./servidor";
import { DECIDE, ESPERA_MAXIMA, frase, reloj, tiempos, trabajando, vistaEn, type Paso } from "./vista";

const CERRADA = ["integrada", "cancelada"];

type Props = {
  avisos: Aviso[];
  detalle: Detalle | null;
  titulo: string;
  nota: string;
  /** En vivo el tiempo sigue al reloj; en una grabación lo mueve el reproductor. */
  vivo: boolean;
  desconectada?: boolean;
  decidir?: (orden: Orden, version: string, comentario: string) => Promise<void>;
  /** Si aprobar un cambio abre su PR en GitHub. */
  publica?: boolean;
  acciones?: ReactNode;
};

const sinMovimiento = matchMedia("(prefers-reduced-motion: reduce)");

export function Sala({ avisos, detalle, titulo, nota, vivo, desconectada, decidir, publica, acciones }: Props) {
  const cuando = useMemo(() => tiempos(avisos), [avisos]);
  const grabado = cuando.at(-1) ?? 0;
  const [t, setT] = useState(0);
  const [corre, setCorre] = useState(vivo || !sinMovimiento.matches);
  const [enPunta, setEnPunta] = useState(vivo);
  const [rapidez, setRapidez] = useState(1);
  const [elegido, setElegido] = useState<Paso>("historia");
  const [siguiendo, setSiguiendo] = useState(true);
  const llegada = useRef(performance.now());

  const completa = useMemo(() => vistaEn(avisos, cuando, Infinity), [avisos, cuando]);
  useEffect(() => {
    llegada.current = performance.now();
  }, [avisos]);

  const activa = trabajando(completa).length > 0 && !CERRADA.includes(completa.estado);
  const total = vivo && enPunta ? Math.max(grabado, t) : grabado;

  useEffect(() => {
    if (!corre) return;
    let previo = performance.now();
    let cuadro = 0;
    let dibujado = 0;
    const paso = (ahora: number) => {
      const dt = Math.min(100, ahora - previo);
      previo = ahora;
      if (ahora - dibujado > 48) {
        const salto = Math.min(150, ahora - (dibujado || ahora));
        dibujado = ahora;
        setT((x) => {
          if (vivo && enPunta) {
            const desde = ahora - llegada.current;
            const extra = desconectada ? 0 : activa ? desde : Math.min(desde, ESPERA_MAXIMA);
            return grabado + (CERRADA.includes(completa.estado) ? 0 : extra);
          }
          return Math.min(grabado, x + Math.max(dt, salto) * rapidez);
        });
      }
      cuadro = requestAnimationFrame(paso);
    };
    cuadro = requestAnimationFrame(paso);
    return () => cancelAnimationFrame(cuadro);
  }, [corre, vivo, enPunta, activa, grabado, rapidez, desconectada, completa.estado]);

  const hasta = avisos.length ? cuando.findLastIndex((x) => x <= t) : -1;
  const vista = useMemo(() => vistaEn(avisos, cuando, cuando[hasta] ?? -1), [avisos, cuando, hasta]);
  const activos = trabajando(vista);
  const decide = DECIDE[vista.estado];
  const detenida = vista.estado === "bloqueada";
  const foco =
    decide ??
    activos[0] ??
    (vista.estado === "integrada" ? "main" : detenida ? "historia" : undefined);
  const paso = siguiendo ? (foco ?? elegido) : elegido;
  useEffect(() => {
    if (siguiendo && foco) setElegido(foco);
  }, [siguiendo, foco]);

  const elegir = useCallback((p: Paso) => {
    setElegido(p);
    setSiguiendo(false);
  }, []);
  const mover = useCallback((x: number) => {
    setEnPunta(false);
    setCorre(false);
    setT(x);
  }, []);
  const termino = t >= grabado;
  const puedeDecidir = vivo && enPunta && !desconectada ? decidir : undefined;
  const mensaje = desconectada ? "Sin conexión con la plataforma" : frase(vista);

  return (
    <>
      <header>
        <div className="titulo">
          <h1>{titulo}</h1>
          <p className="suave">{nota}</p>
        </div>
        <dl>
          <div>
            <dt>{detalle ? `de $${detalle.costo_maximo} USD estimados` : "USD estimados"}</dt>
            <dd>${vista.costo.toFixed(2)}</dd>
          </div>
          <div>
            <dt>de trabajo</dt>
            <dd>{reloj(t)}</dd>
          </div>
          <div>
            <dt>{activos.length === 1 ? "agente activo" : "agentes activos"}</dt>
            <dd>{activos.length}</dd>
          </div>
        </dl>
        {acciones}
      </header>
      <main>
        <section className={`mapa ${desconectada ? "corte" : ""}`} aria-label="Recorrido de la tarea entre agentes">
          <button
            type="button"
            className={`aviso ${desconectada ? "corte" : decide || detenida || vista.pr === "fallo" ? "decide" : ""}`}
            onClick={() => {
              setSiguiendo(true);
              document.getElementById("detalle")?.scrollIntoView({ block: "nearest" });
            }}
          >
            <span aria-live="polite">{mensaje}</span>
          </button>
          <Grafo vista={vista} ahora={t} quieto={!corre || desconectada === true} elegido={paso} elegir={elegir} />
        </section>
        <Panel
          vista={vista}
          detalle={detalle}
          paso={paso}
          siguiendo={siguiendo}
          seguir={() => setSiguiendo((x) => !x)}
          decidir={puedeDecidir}
          publica={publica}
        />
      </main>
      <footer aria-label="Línea de tiempo">
        <div className="fila">
          {vivo ? (
            <button
              type="button"
              className="principal"
              onClick={() => {
                setCorre(true);
                setEnPunta(true);
              }}
            >
              {desconectada ? "Reconectando" : enPunta ? "En vivo" : "Volver al vivo"}
            </button>
          ) : (
            <button
              type="button"
              className="principal"
              onClick={() => {
                if (termino) setT(0);
                setCorre(termino || !corre);
                setSiguiendo(true);
              }}
            >
              {termino ? "Repetir" : corre ? "Pausar" : "Reproducir"}
            </button>
          )}
          {!(vivo && enPunta) && (
            <button type="button" onClick={() => setRapidez((x) => (x === 4 ? 1 : x * 2))}>
              Velocidad {rapidez}x
            </button>
          )}
          {vivo && !enPunta && (
            <button
              type="button"
              onClick={() => {
                if (termino) setT(0);
                setCorre(termino || !corre);
              }}
            >
              {corre && !termino ? "Pausar" : "Repetir desde aquí"}
            </button>
          )}
        </div>
        <Linea completa={completa} t={t} total={total} mover={mover} />
      </footer>
    </>
  );
}
