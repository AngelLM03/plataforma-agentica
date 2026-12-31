import { useState } from "react";
import { Cambio } from "./Cambio";
import { esAgente, type Detalle } from "./eventos";
import type { Orden } from "./servidor";
import { CONDICION, condicion, DECIDE, NOMBRE, reloj, ultimo, type Paso, type Vista } from "./vista";

const TITULO: Record<string, { pregunta: string; si: string; orden: Orden }> = {
  lista: { pregunta: "¿Apruebas esta historia?", si: "Aprobar historia", orden: "aprobar_historia" },
  plan_por_aprobar: { pregunta: "¿Apruebas este plan?", si: "Aprobar plan", orden: "aprobar_plan" },
  pr_por_aprobar: { pregunta: "¿Apruebas este cambio?", si: "Aprobar cambio", orden: "integrar" },
};

type Props = {
  vista: Vista;
  detalle: Detalle | null;
  paso: Paso;
  siguiendo: boolean;
  seguir(): void;
  /** Sin esta función la decisión se muestra, pero no se puede tomar. */
  decidir?: (orden: Orden, version: string, comentario: string) => Promise<void>;
  publica?: boolean;
};

export function Panel({ vista, detalle, paso, siguiendo, seguir, decidir, publica }: Props) {
  const cond = condicion(vista, paso);
  const trabajo = esAgente(paso) ? ultimo(vista, paso) : undefined;
  const hechos = vista.hechos.filter((h) => h.paso === paso).toReversed();
  const nota = trabajo?.fin === null ? trabajo.notas.at(-1)?.texto : undefined;
  const resumen =
    nota ??
    hechos[0]?.texto ??
    (cond === "espera" ? "Todavía no le toca. Empieza cuando termine el paso anterior." : "");
  return (
    <aside className="panel" aria-label="Detalle" id="detalle" tabIndex={-1}>
      <div className="encabezado">
        <div>
          <h2>{NOMBRE[paso]}</h2>
          <p className="suave">{CONDICION[cond]}</p>
        </div>
        <button type="button" onClick={seguir} aria-pressed={siguiendo}>
          {siguiendo ? "Siguiendo" : "Seguir al activo"}
        </button>
      </div>
      {cond !== "decide" && <p className="resumen">{resumen}</p>}
      {cond === "decide" && (
        <Decision key={vista.estado + vista.plan + vista.commit} {...{ vista, detalle, decidir, publica }} />
      )}
      {paso === "main" && vista.direccion.startsWith("https://github.com/") && (
        <p>
          <a className="boton" href={vista.direccion} target="_blank" rel="noreferrer">
            Revisar e integrar en GitHub
          </a>
        </p>
      )}
      {cond === "error" && decidir && (
        <Seguir
          key={vista.estado + paso}
          orden={paso === "historia" ? "reanudar" : paso === "main" ? "publicar" : "continuar"}
          decidir={decidir}
        />
      )}
      <ol className="hechos">
        {hechos.map((h) => (
          <li key={h.id} className={h.alerta ? "alerta" : ""}>
            <time>{reloj(h.t)}</time>
            <span>{h.texto}</span>
          </li>
        ))}
      </ol>
    </aside>
  );
}

const pieDelCambio = (repo: string, publica?: boolean) =>
  publica
    ? `Al aprobar se abre un PR en ${repo}. El último paso, integrarlo, lo das tú en GitHub.`
    : `Al aprobar se cierra la tarea. El código no se sube a ${repo}.`;

/** Lo que se puede hacer cuando algo se detuvo. */
function Seguir({ orden, decidir }: { orden: Orden; decidir: NonNullable<Props["decidir"]> }) {
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const reanudar = orden === "reanudar";
  const publicar = orden === "publicar";
  return (
    <section className="decision">
      <h3>{reanudar ? "¿Le das más margen?" : "¿Lo intentas otra vez?"}</h3>
      <p>
        {reanudar
          ? "Podrá usar hasta 2 USD estimados y 30 minutos más. Vuelve a planear y conserva el código ya entregado."
          : publicar
            ? "Tu aprobación sigue guardada. Solo se repite el envío a GitHub."
            : "El agente repite solo este paso."}
      </p>
      <p className="error" aria-live="polite">
        {error}
      </p>
      <button
        className="principal"
        type="button"
        disabled={enviando}
        onClick={() => {
          setEnviando(true);
          setError("");
          decidir(orden, "", "")
            .catch((e: unknown) =>
              setError(e instanceof Error ? e.message : "No se pudo enviar. Intenta otra vez."),
            )
            .finally(() => setEnviando(false));
        }}
      >
        {enviando ? "Enviando" : reanudar ? "Dar más margen" : "Reintentar"}
      </button>
    </section>
  );
}

function Decision({
  vista,
  detalle,
  decidir,
  publica,
}: Pick<Props, "vista" | "detalle" | "decidir" | "publica">) {
  const [comentario, setComentario] = useState("");
  const [error, setError] = useState("");
  const [enviando, setEnviando] = useState(false);
  const t = TITULO[vista.estado]!;
  const paso = DECIDE[vista.estado]!;
  const actual = detalle?.estado === vista.estado ? detalle : null;
  const version =
    paso === "historia" ? actual?.historia : paso === "plan" ? actual?.plan : actual?.commit;
  const texto = paso === "historia" ? actual?.historia_texto : actual?.plan_texto;

  const mandar = async (orden: Orden) => {
    if (!decidir || !version) return;
    if (orden === "pedir_cambios" && !comentario.trim()) {
      setError("Escribe qué debe cambiar.");
      document.getElementById("comentario")?.focus();
      return;
    }
    setEnviando(true);
    setError("");
    try {
      await decidir(orden, version, comentario);
    } catch (e) {
      setError(e instanceof Error ? e.message : "No se pudo enviar. Intenta otra vez.");
      setEnviando(false);
    }
  };

  return (
    <section className="decision">
      <h3>{t.pregunta}</h3>
      {paso === "pr" ? (
        <>
          <p className="texto">{ultimo(vista, "revisor")?.detalle || "Falta el informe del Revisor"}</p>
          {(["pruebas", "seguridad"] as const).map((x) => (
            <details key={x}>
              <summary>
                <span>Informe de {NOMBRE[x]}</span>
              </summary>
              <p className="texto">{ultimo(vista, x)?.detalle || "Sin hallazgos"}</p>
            </details>
          ))}
          {decidir && actual && version && <Cambio id={actual.id} version={version} />}
        </>
      ) : (
        <p className="texto">{texto ?? "Cargando el contenido"}</p>
      )}
      {actual?.repo && <p className="repo">{paso === "pr" ? pieDelCambio(actual.repo, publica) : `Los agentes trabajarán en ${actual.repo}`}</p>}
      {decidir ? (
        <>
          {paso !== "historia" && (
            <label>
              Qué debe cambiar
              <textarea
                id="comentario"
                value={comentario}
                aria-describedby="error-decision"
                onChange={(e) => {
                  setComentario(e.target.value);
                  setError("");
                }}
              />
            </label>
          )}
          <p id="error-decision" className="error" aria-live="polite">
            {error}
          </p>
          <div className="fila">
            <button
              className="principal"
              type="button"
              disabled={enviando || !version}
              onClick={() => void mandar(t.orden)}
            >
              {enviando ? "Enviando" : paso === "pr" && publica ? "Aprobar y abrir PR" : t.si}
            </button>
            {paso !== "historia" && (
              <button
                type="button"
                disabled={enviando || !version}
                onClick={() => void mandar("pedir_cambios")}
              >
                Pedir cambios
              </button>
            )}
          </div>
        </>
      ) : (
        <p className="error-no">En esta grabación la decisión ya se tomó.</p>
      )}
    </section>
  );
}
