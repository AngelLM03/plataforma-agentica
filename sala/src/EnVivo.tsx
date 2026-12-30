import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import type { Aviso, Detalle } from "./eventos";
import { Sala } from "./Sala";
import { crear, guardarClave, listar, ordenar, Rechazo, seguir, tomarClave, ver, type Orden } from "./servidor";

const FINAL = ["integrada", "cancelada"];

export function EnVivo() {
  const [clave, setClave] = useState(tomarClave);
  const [tareas, setTareas] = useState<Detalle[] | null>(null);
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
    listar()
      .then((l) => {
        setTareas(l);
        setProblema("");
        setId((x) => x || (l.findLast((y) => !FINAL.includes(y.estado)) ?? l.at(-1))?.id || "");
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

  const abierta = detalle && !FINAL.includes(detalle.estado);
  const acciones = (
    <div className="fila acciones">
      {tareas.length > 1 && (
        <select aria-label="Tarea" value={id} onChange={(e) => setId(e.target.value)}>
          {tareas.map((x) => (
            <option key={x.id}>{x.id}</option>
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
          titulo={detalle?.historia_texto.split("\n")[0]?.slice(0, 90) ?? id}
          nota={conectada ? id : `${id}. Sin conexión: esto es lo último que llegó.`}
          desconectada={!conectada}
          decidir={decidir}
          acciones={acciones}
        />
      ) : (
        <div className="vacia">
          <h1>Todavía no hay tareas</h1>
          <p>Escribe la primera historia y verás a los agentes trabajar en ella.</p>
          <button className="principal" type="button" onClick={() => dialogo.current?.showModal()}>
            Nueva tarea
          </button>
        </div>
      )}
      <Nueva
        referencia={dialogo}
        alCrear={(d) => {
          setTareas((x) => [...(x ?? []), d]);
          setId(d.id);
        }}
      />
      <dialog ref={cancelar} aria-labelledby="titulo-cancelar">
        <h2 id="titulo-cancelar">¿Cancelar {id}?</h2>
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
  alCrear,
}: {
  referencia: React.RefObject<HTMLDialogElement | null>;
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
          crear({ id: campo("id"), historia: campo("historia"), riesgo: campo("riesgo") })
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
          Identificador
          <input name="id" required pattern="[A-Za-z0-9_\-]{1,40}" placeholder="HU-02" />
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
