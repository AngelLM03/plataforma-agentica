import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import type { Aviso, Detalle, Iniciativa } from "./eventos";
import { Sala } from "./Sala";
import {
  crear,
  guardarClave,
  listar,
  listarIniciativas,
  ordenar,
  Rechazo,
  seguir,
  tomarClave,
  ver,
  type Orden,
} from "./servidor";

const FINAL = ["integrada", "cancelada"];
/** La que conviene abrir: la abierta más reciente o, si no hay, la última. */
const preferida = (l: Detalle[]) =>
  (l.findLast((x) => !FINAL.includes(x.estado)) ?? l.at(-1))?.id ?? "";

export function EnVivo() {
  const [clave, setClave] = useState(tomarClave);
  const [tareas, setTareas] = useState<Detalle[] | null>(null);
  const [iniciativas, setIniciativas] = useState<Iniciativa[]>([]);
  const [filtro, setFiltro] = useState("");
  const [id, setId] = useState("");
  const [avisos, setAvisos] = useState<Aviso[]>([]);
  const [detalle, setDetalle] = useState<Detalle | null>(null);
  const [conectada, setConectada] = useState(true);
  const [problema, setProblema] = useState("");
  const [errorCancelar, setErrorCancelar] = useState("");
  const dialogo = useRef<HTMLDialogElement>(null);
  const cancelar = useRef<HTMLDialogElement>(null);

  const fallar = useCallback((e: unknown) => {
    if (e instanceof Rechazo && e.codigo === 401) {
      setClave("");
      setProblema("La clave no es correcta. Cópiala otra vez de la ventana donde arrancó.");
    } else setProblema("No encuentro la plataforma. Revisa que siga abierta y recarga la página.");
  }, []);

  useEffect(() => {
    if (!clave) return;
    Promise.all([listar(), listarIniciativas()])
      .then(([l, i]) => {
        setIniciativas(i);
        setTareas(l);
        setProblema("");
        setId((x) => x || preferida(l));
      })
      .catch(fallar);
  }, [clave, fallar]);

  useEffect(() => {
    if (!id) return;
    const corte = new AbortController();
    setAvisos([]);
    setDetalle(null);
    setConectada(true);
    seguir(
      id,
      (nuevos) => {
        setAvisos((x) => [...x, ...nuevos]);
        if (nuevos.some((a) => a.tipo.startsWith("tarea.")))
          ver(id)
            .then((d) => !corte.signal.aborted && setDetalle(d))
            .catch(() => undefined);
      },
      setConectada,
      corte.signal,
    ).catch(fallar);
    return () => corte.abort();
  }, [id, fallar]);

  const decidir = useCallback(
    async (orden: Orden, version: string, comentario: string) => {
      setDetalle(await ordenar(id, orden, version, comentario));
    },
    [id],
  );

  if (!clave)
    return (
      <form
        className="entrada"
        onSubmit={(e: FormEvent<HTMLFormElement>) => {
          e.preventDefault();
          const x = String(new FormData(e.currentTarget).get("clave") ?? "").trim();
          if (!x) return;
          guardarClave(x);
          setClave(x);
        }}
      >
        <h1>Sala de agentes</h1>
        <label>
          Clave de la sesión
          <input name="clave" type="password" autoComplete="off" required />
        </label>
        <p className="suave">Aparece en la ventana donde arrancaste la plataforma.</p>
        <p className="error" aria-live="polite">
          {problema}
        </p>
        <button className="principal">Entrar</button>
      </form>
    );
  if (problema) return <p className="cargando">{problema}</p>;
  if (!tareas) return <p className="cargando">Abriendo la sala</p>;

  const visibles = tareas.filter((x) => !filtro || x.iniciativa === filtro);
  const tarea = tareas.find((x) => x.id === id);
  const nombre = iniciativas.find((x) => x.id === tarea?.iniciativa)?.nombre ?? tarea?.iniciativa;
  const publica = Boolean(iniciativas.find((x) => x.id === tarea?.iniciativa)?.publica);
  const lugar = [tarea?.codigo ?? id, nombre].filter(Boolean).join(" en ");
  const abierta = id && detalle && !FINAL.includes(detalle.estado);
  const acciones = (
    <div className="fila acciones">
      {iniciativas.length > 1 && (
        <select
          aria-label="Iniciativa"
          value={filtro}
          onChange={(e) => {
            const f = e.target.value;
            setFiltro(f);
            if (f && tarea?.iniciativa !== f)
              setId(preferida(tareas.filter((x) => x.iniciativa === f)));
            else if (!id) setId(preferida(tareas));
          }}
        >
          <option value="">Todas las iniciativas</option>
          {iniciativas.map((x) => (
            <option key={x.id} value={x.id}>
              {x.nombre}
            </option>
          ))}
        </select>
      )}
      {visibles.length > 1 && (
        <select aria-label="Tarea" value={id} onChange={(e) => setId(e.target.value)}>
          {visibles.map((x) => (
            <option key={x.id} value={x.id}>
              {filtro || iniciativas.length < 2
                ? x.codigo
                : `${x.codigo}, ${iniciativas.find((y) => y.id === x.iniciativa)?.nombre ?? x.iniciativa}`}
            </option>
          ))}
        </select>
      )}
      <button type="button" onClick={() => dialogo.current?.showModal()}>
        Nueva tarea
      </button>
      {abierta && (
        <button type="button" onClick={() => {
            setErrorCancelar("");
            cancelar.current?.showModal();
          }}>
          Cancelar tarea
        </button>
      )}
    </div>
  );
  return (
    <>
      {id ? (
        <Sala
          key={id}
          vivo
          avisos={avisos}
          detalle={detalle}
          titulo={detalle?.historia_texto.split("\n")[0]?.replace(/^#+\s*/, "").slice(0, 90) ?? lugar}
          nota={conectada ? lugar : `${lugar}. Sin conexión: esto es lo último que llegó.`}
          desconectada={!conectada}
          decidir={decidir}
          publica={publica}
          acciones={acciones}
        />
      ) : (
        <div className="vacia">
          {filtro && acciones}
          <h1>{filtro ? "Esta iniciativa no tiene tareas" : "Todavía no hay tareas"}</h1>
          <p>Escribe la primera historia y verás a los agentes trabajar en ella.</p>
          {!filtro && (
            <button className="principal" type="button" onClick={() => dialogo.current?.showModal()}>
              Nueva tarea
            </button>
          )}
        </div>
      )}
      <Nueva
        referencia={dialogo}
        iniciativas={iniciativas}
        elegida={filtro}
        alCrear={(d) => {
          if (filtro && filtro !== d.iniciativa) setFiltro("");
          setTareas((x) => [...(x ?? []), d]);
          setId(d.id);
        }}
      />
      <dialog ref={cancelar} aria-labelledby="titulo-cancelar">
        <h2 id="titulo-cancelar">¿Cancelar {lugar}?</h2>
        <p>Los agentes dejan de avanzar y no se puede reanudar. La bitácora se conserva.</p>
        <p className="error" aria-live="polite">
          {errorCancelar}
        </p>
        <div className="fila">
          <button
            type="button"
            className="principal"
            onClick={() => {
              decidir("cancelar", "", "")
                .then(() => cancelar.current?.close())
                .catch((x: unknown) =>
                  setErrorCancelar(
                    x instanceof Rechazo
                      ? x.message
                      : "No se canceló: no encuentro la plataforma. Revisa que siga abierta.",
                  ),
                );
            }}
          >
            Cancelar tarea
          </button>
          <button type="button" onClick={() => cancelar.current?.close()}>
            Volver
          </button>
        </div>
      </dialog>
    </>
  );
}

function Nueva({
  referencia,
  iniciativas,
  elegida,
  alCrear,
}: {
  referencia: React.RefObject<HTMLDialogElement | null>;
  iniciativas: Iniciativa[];
  elegida: string;
  alCrear(d: Detalle): void;
}) {
  const [error, setError] = useState("");
  return (
    <dialog ref={referencia} aria-labelledby="titulo-nueva">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const formulario = e.currentTarget;
          const f = new FormData(formulario);
          const campo = (n: string) => String(f.get(n) ?? "").trim();
          crear({
            iniciativa: campo("iniciativa"),
            codigo: campo("codigo"),
            historia: campo("historia"),
            riesgo: campo("riesgo"),
          })
            .then((d) => {
              alCrear(d);
              formulario.reset();
              setError("");
              referencia.current?.close();
            })
            .catch((x: unknown) =>
              setError(x instanceof Rechazo ? x.message : "No encuentro la plataforma."),
            );
        }}
      >
        <h2 id="titulo-nueva">Nueva tarea</h2>
        <label>
          Iniciativa
          <select name="iniciativa" key={elegida} defaultValue={elegida} required>
            {iniciativas.length > 1 && <option value="">Elige dónde trabajarán los agentes</option>}
            {iniciativas.map((x) => (
              <option key={x.id} value={x.id}>
                {x.nombre} ({x.repo})
              </option>
            ))}
          </select>
        </label>
        <label>
          Identificador
          <input name="codigo" required pattern="[A-Za-z0-9_\-]{1,40}" placeholder="HU-02" />
        </label>
        <label>
          Historia y criterios
          <textarea name="historia" required maxLength={20000} />
        </label>
        <label>
          Riesgo
          <select name="riesgo">
            <option value="bajo">Bajo</option>
            <option value="medio">Medio</option>
          </select>
        </label>
        <p className="error" aria-live="polite">
          {error}
        </p>
        <div className="fila">
          <button className="principal">Crear tarea</button>
          <button type="button" onClick={() => referencia.current?.close()}>
            Volver
          </button>
        </div>
      </form>
    </dialog>
  );
}
