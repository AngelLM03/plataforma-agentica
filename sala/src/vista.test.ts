import { describe, expect, it } from "vitest";
import type { Aviso } from "./eventos";
import { grabacion } from "./ejecucionGrabada";
import { condicion, ESPERA_MAXIMA, frase, tiempos, trabajando, vistaEn } from "./vista";

const avisos = grabacion.avisos;
const cuando = tiempos(avisos);
const fin = cuando.at(-1) ?? 0;
const tras = (tipo: string, n = 0) => {
  const i = avisos.flatMap((a, k) => (a.tipo === tipo ? [k] : []))[n] ?? -1;
  return vistaEn(avisos, cuando, cuando[i] ?? -1);
};
const aviso = (numero: number, tipo: string, datos = {}, segundos = numero): Aviso => ({
  v: 1,
  numero,
  tarea: "T",
  tipo,
  momento: new Date(segundos * 1000).toISOString(),
  datos,
});
const ver = (...lista: Aviso[]) => vistaEn(lista, tiempos(lista), Infinity);

describe("una ejecución real de la plataforma", () => {
  it("termina integrada, con todo listo y sin nadie trabajando", () => {
    const v = vistaEn(avisos, cuando, fin);
    expect(frase(v)).toBe("Tarea aprobada y cerrada");
    expect(trabajando(v)).toEqual([]);
    expect(condicion(v, "main")).toBe("listo");
    expect(v.costo).toBeCloseTo(0.4);
  });

  it("se detiene en el plan y lo señala", () => {
    const v = tras("tarea.plan_entregado");
    expect(condicion(v, "plan")).toBe("decide");
    expect(condicion(v, "programador")).toBe("espera");
  });

  it("muestra el fallo y lo regresa al programador", () => {
    const v = tras("tarea.verificacion_registrada");
    expect(condicion(v, "pruebas")).toBe("hallazgos");
    expect(condicion(v, "seguridad")).toBe("listo");
    expect(v.viajes.filter((x) => x.regreso).map((x) => [x.de, x.a])).toEqual([
      ["pruebas", "programador"],
    ]);
    expect(condicion(vistaEn(avisos, cuando, fin), "pruebas")).toBe("listo");
  });

  it("retroceder da la misma vista que haber llegado", () => {
    const medio = cuando[20] ?? 0;
    const solo = avisos.filter((_, i) => (cuando[i] ?? 0) <= medio);
    expect(vistaEn(avisos, cuando, medio)).toEqual(vistaEn(solo, tiempos(solo), medio));
  });
});

describe("casos difíciles", () => {
  it("acorta la espera de una persona, no el trabajo de un agente", () => {
    const lista = [
      aviso(1, "tarea.creada", { estado: "lista" }, 0),
      aviso(2, "tarea.historia_aprobada", { estado: "planeando" }, 7200),
      aviso(3, "agente.inicio", { agente: "planificador", ejecucion: "a" }, 7200),
      aviso(4, "agente.fin", { agente: "planificador", ejecucion: "a" }, 7260),
    ];
    expect(tiempos(lista)).toEqual([0, ESPERA_MAXIMA, ESPERA_MAXIMA, ESPERA_MAXIMA + 60_000]);
  });

  it("un trabajo que nunca avisó su fin queda interrumpido al reintentar", () => {
    const v = ver(
      aviso(1, "agente.inicio", { agente: "programador", ejecucion: "a" }),
      aviso(2, "agente.inicio", { agente: "programador", ejecucion: "b" }),
    );
    expect(v.trabajos.map((x) => x.resultado)).toEqual(["interrumpido", null]);
    expect(trabajando(v)).toEqual(["programador"]);
  });

  it("explica por qué se detuvo", () => {
    const v = ver(aviso(1, "tarea.bloqueada", { estado: "bloqueada", motivo: "costo" }));
    expect(frase(v)).toBe("Detenida: llegó al límite de costo");
    expect(condicion(v, "historia")).toBe("error");
  });

  it("un agente a medio trabajo se ve detenido al cancelar", () => {
    const v = ver(
      aviso(1, "agente.inicio", { agente: "planificador", ejecucion: "a" }),
      aviso(2, "tarea.cancelada", { estado: "cancelada" }),
    );
    expect(condicion(v, "planificador")).toBe("detenido");
  });

  it("al cancelar en una decisión, lo interrumpido es esa decisión", () => {
    const v = ver(
      aviso(1, "tarea.creada", { estado: "lista" }),
      aviso(2, "tarea.plan_entregado", { estado: "plan_por_aprobar" }),
      aviso(3, "tarea.cancelada", { estado: "cancelada" }),
    );
    expect(condicion(v, "plan")).toBe("detenido");
    expect(condicion(v, "historia")).toBe("listo");
    expect(v.hechos.at(-1)).toMatchObject({ paso: "plan", texto: "Cancelas la tarea" });
  });

  it("explica por qué se rechazó una entrega", () => {
    const v = ver(
      aviso(1, "tarea.entrega_rechazada", {
        estado: "programando",
        actor: "programador",
        detalle: "Cambió archivos fuera del plan: 'src/pagos.py'",
      }),
    );
    expect(v.hechos.at(-1)).toMatchObject({ paso: "programador", alerta: true });
    expect(v.hechos.at(-1)?.texto).toContain("src/pagos.py");
  });

  it("ignora lo que no conoce", () => {
    const v = ver(
      aviso(1, "tarea.creada", { estado: "lista" }),
      aviso(2, "agente.baila", { agente: "pruebas", ejecucion: "x" }),
      aviso(3, "agente.inicio", { agente: "desconocido", ejecucion: "y" }),
      aviso(4, "otra.cosa"),
    );
    expect(v.trabajos).toEqual([]);
    expect(v.estado).toBe("lista");
  });
});

it("cuenta qué pasó con el PR y deja reintentar", () => {
  const base = aviso(1, "tarea.integrada", { estado: "integrada" });
  const fallo = ver(base, aviso(2, "pr.inicio"), aviso(3, "pr.fallo", { motivo: "x" }));
  expect(condicion(fallo, "main")).toBe("error");
  expect(condicion(fallo, "pr")).toBe("listo");
  expect(frase(fallo)).toBe("Aprobado, pero falta abrir el PR");
  const bien = ver(base, aviso(2, "pr.fallo"), aviso(3, "pr.inicio"), aviso(4, "pr.abierto", { direccion: "https://github.com/a" }));
  expect(condicion(bien, "main")).toBe("listo");
  expect(bien.direccion).toBe("https://github.com/a");
});
