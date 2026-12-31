/**
 * Convierte avisos en lo que se dibuja. Todo es puro: el vivo, la repetición y las pruebas usan
 * el mismo código, y mover la línea de tiempo solo cambia hasta dónde se leen los avisos.
 */
import { AGENTES, esAgente, type Agente, type Aviso } from "./eventos";

export type Paso = Agente | "historia" | "plan" | "pr" | "main";
export type Resultado = "bien" | "con_hallazgos" | "error" | "interrumpido";

export type Trabajo = {
  id: string;
  agente: Agente;
  inicio: number;
  fin: number | null;
  resultado: Resultado | null;
  detalle: string;
  notas: { t: number; texto: string }[];
};

export type Viaje = { id: number; de: Paso; a: Paso; t: number; regreso: boolean };
export type Hecho = { id: number; t: number; paso: Paso; texto: string; alerta: boolean };

export type Vista = {
  estado: string;
  /** Dónde iba la tarea cuando se canceló o se bloqueó. */
  previo: string;
  plan: string;
  commit: string;
  costo: number;
  fallos: number;
  motivo: string;
  /** Cómo va el PR de un cambio aprobado. */
  pr: "" | "abriendo" | "abierto" | "fallo";
  direccion: string;
  trabajos: Trabajo[];
  viajes: Viaje[];
  hechos: Hecho[];
};

const VACIA: Vista = {
  estado: "",
  previo: "",
  plan: "",
  commit: "",
  costo: 0,
  fallos: 0,
  motivo: "",
  pr: "",
  direccion: "",
  trabajos: [],
  viajes: [],
  hechos: [],
};

/** Una espera larga de la persona se muestra como máximo así de larga. */
export const ESPERA_MAXIMA = 3000;

export const DECIDE: Record<string, Paso> = {
  lista: "historia",
  plan_por_aprobar: "plan",
  pr_por_aprobar: "pr",
};

/** Segundo a segundo de cada aviso, sin las esperas largas en que nadie trabaja. */
export function tiempos(avisos: Aviso[]): number[] {
  const abiertos = new Set<string>();
  let t = 0;
  let previo = avisos[0] ? Date.parse(avisos[0].momento) : 0;
  return avisos.map((a) => {
    const real = Date.parse(a.momento);
    const paso = Math.max(0, real - previo);
    t += abiertos.size ? paso : Math.min(paso, ESPERA_MAXIMA);
    previo = Math.max(previo, real);
    const id = a.datos.ejecucion;
    if (a.tipo === "agente.inicio" && id) abiertos.add(id);
    if (a.tipo === "agente.fin" && id) abiertos.delete(id);
    return t;
  });
}

const abierto = (v: Vista, agente: Agente) =>
  v.trabajos.findLast((x) => x.agente === agente && x.fin === null);

export const ultimo = (v: Vista, agente: Agente) => v.trabajos.findLast((x) => x.agente === agente);

export function aplicar(v: Vista, a: Aviso, t: number): Vista {
  const d = a.datos;
  const viaje = (de: Paso, hacia: Paso, regreso = false, n = 0): Viaje => ({
    id: a.numero * 10 + n,
    de,
    a: hacia,
    t,
    regreso,
  });
  const hecho = (paso: Paso, texto: string, alerta = false): Hecho[] => [
    ...v.hechos,
    { id: a.numero, t, paso, texto, alerta },
  ];

  if (a.tipo.startsWith("agente.")) {
    const agente = d.agente;
    if (!esAgente(agente) || !d.ejecucion) return v;
    if (a.tipo === "agente.inicio") {
      // Si el proceso se cerró de golpe, el trabajo anterior nunca avisó que terminó.
      const previos = v.trabajos.map((x) =>
        x.agente === agente && x.fin === null
          ? { ...x, fin: t, resultado: "interrumpido" as const }
          : x,
      );
      const nuevo: Trabajo = {
        id: d.ejecucion,
        agente,
        inicio: t,
        fin: null,
        resultado: null,
        detalle: "",
        notas: [],
      };
      const llega =
        agente === "revisor"
          ? [viaje("pruebas", "revisor"), viaje("seguridad", "revisor", false, 1)]
          : [];
      return { ...v, trabajos: [...previos, nuevo], viajes: [...v.viajes, ...llega] };
    }
    const cambiar = (f: (x: Trabajo) => Trabajo) =>
      v.trabajos.map((x) => (x.id === d.ejecucion ? f(x) : x));
    if (a.tipo === "agente.nota") {
      const texto = d.texto ?? "";
      return {
        ...v,
        trabajos: cambiar((x) => ({ ...x, notas: [...x.notas, { t, texto }] })),
        hechos: hecho(agente, texto),
      };
    }
    if (a.tipo === "agente.fin") {
      const resultado = (d.resultado ?? "bien") as Resultado;
      const detalle = d.detalle ?? "";
      const mal = resultado !== "bien";
      const texto = resultado === "error" ? "Se detuvo por un error" : detalle;
      return {
        ...v,
        trabajos: cambiar((x) => ({ ...x, fin: t, resultado, detalle })),
        hechos: texto ? hecho(agente, texto, mal) : v.hechos,
      };
    }
    return v;
  }
  if (a.tipo === "pr.inicio") return { ...v, pr: "abriendo" };
  if (a.tipo === "pr.abierto")
    return {
      ...v,
      pr: "abierto",
      direccion: d.direccion ?? "",
      hechos: hecho("main", "El PR está abierto en GitHub"),
    };
  if (a.tipo === "pr.fallo")
    return {
      ...v,
      pr: "fallo",
      hechos: hecho("main", `No se pudo abrir el PR. ${d.motivo ?? ""}`, true),
    };
  if (!a.tipo.startsWith("tarea.")) return v;

  const antes = v.estado;
  const s: Vista = {
    ...v,
    estado: d.estado ?? v.estado,
    previo: antes === "bloqueada" ? v.previo : antes,
    plan: d.plan ?? v.plan,
    commit: d.commit ?? v.commit,
    costo: Number(d.costo ?? v.costo),
    fallos: Number(d.fallos ?? v.fallos),
  };
  const mover = (viajes: Viaje[], hechos = s.hechos): Vista => ({
    ...s,
    viajes: [...s.viajes, ...viajes],
    hechos,
  });

  switch (a.tipo) {
    case "tarea.creada":
      return { ...s, hechos: hecho("historia", "Llega la historia") };
    case "tarea.historia_aprobada":
      return mover([viaje("historia", "planificador")], hecho("historia", "Apruebas la historia"));
    case "tarea.plan_entregado":
      return mover([viaje("planificador", "plan")], hecho("plan", "El plan espera tu decisión"));
    case "tarea.plan_aprobado":
      return mover([viaje("plan", "programador")], hecho("plan", "Apruebas el plan"));
    case "tarea.cambios_pedidos": {
      const en: Paso = antes === "pr_por_aprobar" ? "pr" : "plan";
      const a_quien: Paso = en === "pr" ? "programador" : "planificador";
      return mover([viaje(en, a_quien, true)], hecho(en, `Pides cambios: ${d.comentario ?? ""}`));
    }
    case "tarea.codigo_entregado":
      return mover([
        viaje("programador", "pruebas"),
        viaje("programador", "seguridad", false, 1),
      ]);
    case "tarea.verificacion_registrada": {
      if (d.paso === "si")
        return mover([viaje("revisor", "pr")], hecho("pr", "El código espera tu decisión"));
      const culpables = (["pruebas", "seguridad", "revisor"] as const).filter(
        (x) => ultimo(v, x)?.resultado === "con_hallazgos",
      );
      return mover(
        culpables.map((x, i) => viaje(x, "programador", true, i)),
        hecho("programador", "Recibe los hallazgos para corregir", true),
      );
    }
    case "tarea.entrega_rechazada": {
      const quien = esAgente(d.actor) ? d.actor : "programador";
      return mover([], hecho(quien, `Se rechazó la entrega. ${d.detalle ?? ""}`, true));
    }
    case "tarea.integrada":
      return mover([viaje("pr", "main")], hecho("main", "Apruebas el cambio"));
    case "tarea.bloqueada": {
      const motivo = d.motivo ?? "";
      const texto = `La tarea se detuvo: llegó al límite de ${motivo}`;
      return { ...s, motivo, hechos: hecho("historia", texto, true) };
    }
    case "tarea.reanudada":
      return mover([viaje("historia", "planificador")], hecho("historia", "Reanudas la tarea"));
    case "tarea.cancelada":
      return {
        ...s,
        hechos: hecho(DECIDE[antes] ?? trabajando(v)[0] ?? "historia", "Cancelas la tarea", true),
      };
    default:
      return s;
  }
}

/** La vista en el instante `t`. */
export function vistaEn(avisos: Aviso[], cuando: number[], t: number): Vista {
  let v = VACIA;
  for (let i = 0; i < avisos.length; i++) {
    const a = avisos[i];
    const ta = cuando[i];
    if (!a || ta === undefined || ta > t) break;
    v = aplicar(v, a, ta);
  }
  return v;
}

export type Condicion =
  | "espera"
  | "trabaja"
  | "decide"
  | "listo"
  | "hallazgos"
  | "error"
  | "detenido";

export const CONDICION: Record<Condicion, string> = {
  espera: "En espera",
  trabaja: "Trabajando",
  decide: "Te espera",
  listo: "Listo",
  hallazgos: "Encontró fallas",
  error: "Se detuvo",
  detenido: "Interrumpido",
};

const DESPUES_DEL_PLAN = ["programando", "verificando", "pr_por_aprobar", "integrada"];

export function condicion(v: Vista, paso: Paso): Condicion {
  if (v.estado === "cancelada") {
    const era = condicion({ ...v, estado: v.previo }, paso);
    return era === "decide" || era === "trabaja" ? "detenido" : era;
  }
  if (DECIDE[v.estado] === paso) return "decide";
  if (esAgente(paso)) {
    const x = ultimo(v, paso);
    if (!x) return "espera";
    if (x.fin === null) return "trabaja";
    if (x.resultado === "error") return "error";
    if (x.resultado === "con_hallazgos") return "hallazgos";
    return x.resultado === "interrumpido" ? "detenido" : "listo";
  }
  if (paso === "historia") {
    if (v.estado === "bloqueada") return "error";
    return v.estado ? "listo" : "espera";
  }
  const avance = v.estado === "bloqueada" ? v.previo : v.estado;
  if (paso === "plan") return DESPUES_DEL_PLAN.includes(avance) ? "listo" : "espera";
  if (v.estado !== "integrada") return "espera";
  if (paso === "pr") return "listo";
  return v.pr === "fallo" ? "error" : v.pr === "abriendo" ? "trabaja" : "listo";
}

export const trabajando = (v: Vista): Agente[] => AGENTES.filter((a) => abierto(v, a));

export function frase(v: Vista): string {
  if (v.estado === "lista") return "La historia espera tu aprobación";
  if (v.estado === "plan_por_aprobar") return "El plan espera tu decisión";
  if (v.estado === "pr_por_aprobar") return "El código espera tu decisión";
  if (v.estado === "integrada") {
    if (v.pr === "abriendo") return "Aprobado. Abriendo el PR en GitHub";
    if (v.pr === "abierto") return "Aprobado. El PR está en GitHub";
    if (v.pr === "fallo") return "Aprobado, pero falta abrir el PR";
    return "Tarea aprobada y cerrada";
  }
  if (v.estado === "cancelada") return "Tarea cancelada";
  if (v.estado === "bloqueada") return `Detenida: llegó al límite de ${v.motivo}`;
  const activos = trabajando(v);
  if (activos.length > 1) return `${activos.map((a) => NOMBRE[a]).join(" y ")} trabajan a la vez`;
  if (activos[0]) return `${NOMBRE[activos[0]]} trabaja ahora`;
  const caido = AGENTES.find((a) => ultimo(v, a)?.resultado === "error");
  return caido ? `${NOMBRE[caido]} se detuvo por un error` : "Pasa al siguiente agente";
}

export const NOMBRE: Record<Paso, string> = {
  historia: "Historia",
  planificador: "Planificador",
  plan: "Tú: el plan",
  programador: "Programador",
  pruebas: "Pruebas",
  seguridad: "Seguridad",
  revisor: "Revisor",
  pr: "Tú: el código",
  main: "Aprobado",
};

export const reloj = (ms: number) => {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};
