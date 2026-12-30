import "@fontsource-variable/hanken-grotesk";
import "@xyflow/react/dist/style.css";
import { lazy, StrictMode, Suspense } from "react";
import { createRoot } from "react-dom/client";
import "./estilos.css";

const Pantalla =
  import.meta.env.MODE === "grabacion"
    ? lazy(() => import("./Grabacion").then((m) => ({ default: m.Grabacion })))
    : lazy(() => import("./EnVivo").then((m) => ({ default: m.EnVivo })));

createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <Suspense fallback={<p className="cargando">Abriendo la sala</p>}>
      <Pantalla />
    </Suspense>
  </StrictMode>,
);
