import type { Aviso, Detalle, Iniciativa } from "./eventos";

export class Rechazo extends Error {
  constructor(
    readonly codigo: number,
    mensaje: string,
  ) {
    super(mensaje);
  }
}

/** El servidor da señales cada 5 s; pasado este tiempo sin ninguna, la conexión no sirve. */
export const SILENCIO_MAXIMO = 12_000;
const LUGAR = "sala-clave";

/** La clave llega después de `#` para que nunca viaje en una dirección ni quede en el historial. */
export function tomarClave(): string {
  const enviada = new URLSearchParams(location.hash.slice(1)).get("clave");
  if (enviada) {
    history.replaceState(null, "", location.pathname);
    guardarClave(enviada);
  }
  return sessionStorage.getItem(LUGAR) ?? "";
}
export const guardarClave = (clave: string) => sessionStorage.setItem(LUGAR, clave);

async function pedir(ruta: string, opciones: RequestInit = {}): Promise<Response> {
  const r = await fetch(`/api${ruta}`, {
    ...opciones,
    headers: {
      Authorization: `Bearer ${sessionStorage.getItem(LUGAR) ?? ""}`,
      "Content-Type": "application/json",
      ...opciones.headers,
    },
  });
  if (r.ok) return r;
  const cuerpo = (await r.json().catch(() => null)) as { detail?: unknown } | null;
  const mensaje = typeof cuerpo?.detail === "string" ? cuerpo.detail : "Revisa los datos";
  throw new Rechazo(r.status, mensaje);
}

const enviar = (ruta: string, cuerpo: unknown, clave: string) =>
  pedir(ruta, {
    method: "POST",
    body: JSON.stringify(cuerpo),
    headers: { "Idempotency-Key": clave },
  }).then((r) => r.json() as Promise<Detalle>);

export type Orden =
  | "aprobar_historia"
  | "aprobar_plan"
  | "pedir_cambios"
  | "integrar"
  | "cancelar"
  | "continuar"
  | "reanudar"
  | "publicar";

export const listarIniciativas = () =>
  pedir("/iniciativas").then((r) => r.json() as Promise<Iniciativa[]>);
export const listar = () => pedir("/tareas").then((r) => r.json() as Promise<Detalle[]>);
export const ver = (id: string) =>
  pedir(`/tareas/${encodeURIComponent(id)}`).then((r) => r.json() as Promise<Detalle>);
export const verCambio = (id: string) =>
  pedir(`/tareas/${encodeURIComponent(id)}/cambio`).then(
    (r) => r.json() as Promise<{ commit: string; diferencia: string }>,
  );
export const crear = (tarea: { iniciativa: string; codigo: string; historia: string; riesgo: string }) =>
  enviar("/tareas", tarea, crypto.randomUUID());
export const ordenar = (id: string, orden: Orden, version = "", comentario = "") =>
  enviar(
    `/tareas/${encodeURIComponent(id)}/ordenes`,
    { orden, version, comentario },
    crypto.randomUUID(),
  );

/** Sigue la transmisión y se reconecta sola desde el último aviso recibido. */
export async function seguir(
  id: string,
  alRecibir: (avisos: Aviso[]) => void,
  alCambiar: (conectado: boolean) => void,
  corte: AbortSignal,
): Promise<void> {
  let ultimo = 0;
  let espera = 500;
  while (!corte.aborted) {
    const muda = new AbortController();
    let alarma = setTimeout(() => muda.abort(), SILENCIO_MAXIMO);
    try {
      const r = await pedir(`/tareas/${encodeURIComponent(id)}/eventos`, {
        signal: AbortSignal.any([corte, muda.signal]),
        headers: { "Last-Event-ID": String(ultimo) },
      });
      alCambiar(true);
      espera = 500;
      const lector = r.body!.pipeThrough(new TextDecoderStream()).getReader();
      let resto = "";
      for (;;) {
        const { done, value } = await lector.read();
        if (done) break;
        clearTimeout(alarma);
        alarma = setTimeout(() => muda.abort(), SILENCIO_MAXIMO);
        const partes = (resto + value).split("\n\n");
        resto = partes.pop() ?? "";
        const nuevos = partes.flatMap((p) => {
          const linea = p.split("\n").find((l) => l.startsWith("data: "));
          return linea ? [JSON.parse(linea.slice(6)) as Aviso] : [];
        });
        if (nuevos.length) {
          ultimo = nuevos.at(-1)!.numero;
          alRecibir(nuevos);
        }
      }
    } catch (error) {
      if (corte.aborted) return;
      if (error instanceof Rechazo && error.codigo < 500) throw error;
    } finally {
      clearTimeout(alarma);
    }
    alCambiar(false);
    await new Promise((r) => setTimeout(r, espera));
    espera = Math.min(espera * 2, 8000);
  }
}
