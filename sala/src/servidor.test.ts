import { afterEach, expect, test, vi } from "vitest";
import { seguir, SILENCIO_MAXIMO } from "./servidor";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** Transmisión que saluda y después se queda muda sin cerrarse. */
function muda(corte: AbortSignal) {
  return new Response(
    new ReadableStream({
      start(c) {
        c.enqueue(new TextEncoder().encode(": conectado\n\n"));
        corte.addEventListener("abort", () => c.error(corte.reason));
      },
    }),
  );
}

test("si la plataforma se queda muda, la sala lo dice y vuelve a intentar", async () => {
  vi.useFakeTimers();
  vi.stubGlobal("sessionStorage", { getItem: () => "x" });
  const pedidos = vi.fn(async (_: string, o: RequestInit) => muda(o.signal!));
  vi.stubGlobal("fetch", pedidos);
  const estados: boolean[] = [];
  const corte = new AbortController();
  const fin = seguir("HU-01", () => undefined, (c) => estados.push(c), corte.signal);

  await vi.advanceTimersByTimeAsync(SILENCIO_MAXIMO - 1000);
  expect(estados).toEqual([true]);
  await vi.advanceTimersByTimeAsync(3000);
  expect(estados).toEqual([true, false, true]);
  expect(pedidos).toHaveBeenCalledTimes(2);
  corte.abort();
  await fin;
});
