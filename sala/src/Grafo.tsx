import {
  BaseEdge,
  Handle,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
} from "@xyflow/react";
import { memo, useEffect, useMemo, useRef, useState } from "react";
import { esAgente } from "./eventos";
import { CONDICION, condicion, NOMBRE, ultimo, type Condicion, type Paso, type Vista } from "./vista";

const ICONO: Record<Paso, string> = {
  historia: "M6 3h9l4 4v14H6zM9 11h7M9 15h7",
  planificador: "M4 6l2 2 3-3M12 7h8M4 12l2 2 3-3M12 13h8M4 18l2 2 3-3M12 19h8",
  plan: "M12 11a4 4 0 100-8 4 4 0 000 8zM4 21c0-5 4-7 8-7s8 2 8 7",
  programador: "M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16",
  pruebas: "M9 3h6M10 3v6l-5 10a1.5 1.5 0 001 2h12a1.5 1.5 0 001-2L14 9V3M7 15h10",
  seguridad: "M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6zM9 12l2 2 4-4",
  revisor: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 15a3 3 0 100-6 3 3 0 000 6z",
  pr: "M12 11a4 4 0 100-8 4 4 0 000 8zM4 21c0-5 4-7 8-7s8 2 8 7",
  main: "M7 3v18M7 15c8 0 10-4 10-9M17 6a2 2 0 100-4 2 2 0 000 4",
};
const PASOS = Object.keys(NOMBRE) as Paso[];
const TAMANO = 132;

type Lugar = Record<Paso, [number, number]>;
const ANCHO: Lugar = {
  historia: [0, 0],
  planificador: [180, 0],
  plan: [360, 0],
  programador: [560, 0],
  pruebas: [460, 170],
  seguridad: [660, 230],
  revisor: [360, 330],
  pr: [180, 330],
  main: [0, 330],
};
const ANGOSTO: Lugar = {
  historia: [0, 0],
  planificador: [190, 0],
  plan: [190, 160],
  programador: [0, 160],
  pruebas: [0, 330],
  seguridad: [190, 330],
  revisor: [190, 490],
  pr: [0, 490],
  main: [0, 650],
};

const CAMINOS: { de: Paso; a: Paso; regreso?: boolean }[] = [
  { de: "historia", a: "planificador" },
  { de: "planificador", a: "plan" },
  { de: "plan", a: "programador" },
  { de: "programador", a: "pruebas" },
  { de: "programador", a: "seguridad" },
  { de: "pruebas", a: "revisor" },
  { de: "seguridad", a: "revisor" },
  { de: "revisor", a: "pr" },
  { de: "pr", a: "main" },
  { de: "plan", a: "planificador", regreso: true },
  { de: "pruebas", a: "programador", regreso: true },
  { de: "seguridad", a: "programador", regreso: true },
  { de: "revisor", a: "programador", regreso: true },
  { de: "pr", a: "programador", regreso: true },
];

type DatosNodo = { paso: Paso; cond: Condicion; elegido: boolean; pulso: number; elegir(p: Paso): void };
type DatosCamino = { usado: boolean; viaje: number; regreso: boolean; quieto: boolean };

const RAYOS = Array.from({ length: 48 }, (_, i) => {
  const g = (i / 48) * Math.PI * 2;
  const largo = 5 + Math.abs(Math.sin(i * 2.7) * Math.cos(i * 0.9)) * 12;
  const [x, y] = [Math.cos(g), Math.sin(g)];
  return { d: `M${x * 41} ${y * 41}L${x * (41 + largo)} ${y * (41 + largo)}`, i };
});

const Nodo = memo(({ data }: NodeProps<Node<DatosNodo>>) => {
  const { paso, cond, elegido, pulso, elegir } = data;
  const persona = paso === "plan" || paso === "pr";
  return (
    <button
      type="button"
      className={`nodo ${cond} ${persona ? "persona" : ""} nodrag nopan`}
      aria-pressed={elegido}
      aria-label={`${NOMBRE[paso]}. ${CONDICION[cond]}`}
      onClick={() => elegir(paso)}
    >
      <Handle type="target" position={Position.Top} isConnectable={false} />
      <Handle type="source" position={Position.Top} isConnectable={false} />
      <svg viewBox="-62 -62 124 124" aria-hidden="true">
        {cond === "trabaja" && (
          <g className="rayos">
            {RAYOS.map((r) => (
              <path key={r.i} d={r.d} style={{ animationDelay: `${-((r.i * 7) % 13) * 0.11}s` }} />
            ))}
          </g>
        )}
        {cond === "trabaja" && pulso > 0 && <circle key={pulso} className="pulso" r="40" />}
        {persona ? (
          <rect className="cuerpo" x="-28" y="-28" width="56" height="56" rx="9" transform="rotate(45)" />
        ) : (
          <circle className="cuerpo" r="36" />
        )}
        <path className="icono" d={ICONO[paso]} transform="translate(-18 -18) scale(1.5)" />
        {(cond === "hallazgos" || cond === "error") && (
          <g className="marca" transform="translate(27 -27)">
            <circle r="11" />
            <path d="M0-5v6M0 5v.1" />
          </g>
        )}
        {cond === "detenido" && (
          <g className="marca" transform="translate(27 -27)">
            <circle r="11" />
            <path d="M-3-4v8M3-4v8" />
          </g>
        )}
      </svg>
      <span className="nombre">{NOMBRE[paso]}</span>
      <span className="cond">{cond === "espera" ? "" : CONDICION[cond]}</span>
    </button>
  );
});

const Camino = memo((p: EdgeProps<Edge<DatosCamino>>) => {
  const [x, y, u, v] = [p.sourceX, p.sourceY, p.targetX, p.targetY];
  const [dx, dy] = [u - x, v - y];
  let d: string;
  if (p.data?.regreso) {
    const largo = Math.hypot(dx, dy) || 1;
    const alto = Math.min(90, largo * 0.45);
    d = `M${x} ${y}Q${(x + u) / 2 + (dy / largo) * alto} ${(y + v) / 2 - (dx / largo) * alto} ${u} ${v}`;
  } else if (Math.abs(dx) > Math.abs(dy)) {
    d = `M${x} ${y}C${x + dx / 2} ${y} ${u - dx / 2} ${v} ${u} ${v}`;
  } else {
    d = `M${x} ${y}C${x} ${y + dy / 2} ${u} ${v - dy / 2} ${u} ${v}`;
  }
  const { usado, viaje, regreso, quieto } = p.data!;
  if (regreso && !usado) return null;
  return (
    <>
      <BaseEdge path={d} className={`camino ${regreso ? "regreso" : ""} ${usado ? "usado" : ""}`} />
      {viaje > 0 && !quieto && (
        <g key={viaje} className={`paquete ${regreso ? "regreso" : ""}`}>
          {[0, 1, 2, 3, 4].map((i) => (
            <circle key={i} r={9 - i * 1.4} style={{ offsetPath: `path("${d}")`, animationDelay: `${i * 45}ms` }} />
          ))}
        </g>
      )}
    </>
  );
});

const nodeTypes = { paso: Nodo };
const edgeTypes = { camino: Camino };

type Props = { vista: Vista; ahora: number; quieto: boolean; elegido: Paso; elegir(p: Paso): void };

/** Un viaje se anima solo si acaba de ocurrir; al mover la línea de tiempo no se amontonan. */
const RECIENTE = 1100;

function Lienzo({ vista, ahora, quieto, elegido, elegir }: Props) {
  const caja = useRef<HTMLDivElement>(null);
  const [angosto, setAngosto] = useState(false);
  const { fitView } = useReactFlow();

  useEffect(() => {
    const ro = new ResizeObserver(([e]) => {
      setAngosto((e?.contentRect.width ?? 999) < 540);
      requestAnimationFrame(() => void fitView({ padding: 0.04, maxZoom: 1.25 }));
    });
    ro.observe(caja.current!);
    return () => ro.disconnect();
  }, [fitView]);
  useEffect(() => {
    requestAnimationFrame(() => void fitView({ padding: 0.04, maxZoom: 1.25 }));
  }, [angosto, fitView]);

  const firma = PASOS.map((p) => {
    const pulso = esAgente(p) ? (ultimo(vista, p)?.notas.length ?? 0) : 0;
    return `${condicion(vista, p)}:${pulso}`;
  }).join();
  const nodos = useMemo<Node<DatosNodo>[]>(() => {
    const partes = firma.split(",");
    return PASOS.map((paso, i) => {
      const [cond, pulso] = partes[i]!.split(":") as [Condicion, string];
      const [x, y] = (angosto ? ANGOSTO : ANCHO)[paso];
      return {
        id: paso,
        type: "paso",
        position: { x, y },
        zIndex: 1,
        width: TAMANO,
        height: 150,
        data: { paso, cond, elegido: elegido === paso, pulso: Number(pulso), elegir },
      };
    });
  }, [firma, angosto, elegido, elegir]);

  const caminos = CAMINOS.map(({ de, a, regreso = false }) => {
    const v = vista.viajes.findLast((x) => x.de === de && x.a === a && x.regreso === regreso);
    return { de, a, regreso, usado: !!v, viaje: v && ahora - v.t < RECIENTE ? v.id : 0 };
  });
  const trazo = caminos.map((c) => `${c.usado ? 1 : 0}:${c.viaje}`).join() + quieto;
  const aristas = useMemo<Edge<DatosCamino>[]>(
    () =>
      // Los nodos van siempre encima; entre líneas, manda la más reciente.
      caminos.toSorted((x, y) => +x.usado - +y.usado || x.viaje - y.viaje).map((c) => ({
        id: `${c.de}-${c.a}-${c.regreso}`,
        source: c.de,
        target: c.a,
        type: "camino",
        data: { usado: c.usado, viaje: c.viaje, regreso: c.regreso, quieto },
      })),
    // `trazo` resume todo lo que cambia el dibujo de los caminos.
    [trazo],
  );

  return (
    <div className="lienzo" ref={caja} data-angosto={angosto}>
      <ReactFlow
        nodes={nodos}
        edges={aristas}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        nodesDraggable={false}
        nodesConnectable={false}
        nodesFocusable={false}
        edgesFocusable={false}
        elementsSelectable={false}
        panOnDrag={false}
        zoomOnScroll={false}
        zoomOnPinch={false}
        zoomOnDoubleClick={false}
        preventScrolling={false}
        minZoom={0.3}
        fitView
        fitViewOptions={{ padding: 0.04, maxZoom: 1.25 }}
        proOptions={{ hideAttribution: false }}
      />
    </div>
  );
}

export const Grafo = (p: Props) => (
  <ReactFlowProvider>
    <Lienzo {...p} />
  </ReactFlowProvider>
);
