/** Contrato de eventos, versión 1. Ver docs/eventos.md. */
export type Aviso = {
  v: number;
  numero: number;
  tarea: string;
  tipo: string;
  momento: string;
  datos: Record<string, string>;
};

export type Iniciativa = { id: string; nombre: string; repo: string; publica: string };

export type Detalle = {
  id: string;
  /** El identificador dentro de su iniciativa: dos iniciativas pueden tener su HU-01. */
  codigo: string;
  iniciativa: string;
  repo: string;
  estado: string;
  historia: string;
  historia_texto: string;
  plan: string;
  plan_texto: string;
  commit: string;
  costo_maximo: string;
};

export const AGENTES = ["planificador", "programador", "pruebas", "seguridad", "revisor"] as const;
export type Agente = (typeof AGENTES)[number];

export const esAgente = (x: string | undefined): x is Agente =>
  (AGENTES as readonly string[]).includes(x ?? "");
