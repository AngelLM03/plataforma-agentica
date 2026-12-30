import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// `grabacion` crea una versión que repite una ejecución guardada, sin servidor.
export default defineConfig(({ mode }) => ({
  base: "./",
  plugins: [react()],
  build: {
    assetsInlineLimit: 0,
    outDir: mode === "grabacion" ? "dist-grabacion" : "../src/plataforma/web",
    emptyOutDir: true,
  },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
}));
