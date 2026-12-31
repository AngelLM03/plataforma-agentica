/** Lee la salida de `git diff` para mostrarla por archivo. */
export type Linea = { tipo: "mas" | "menos" | "corte" | "igual"; texto: string };
export type ArchivoCambiado = {
  ruta: string;
  accion: "nuevo" | "borrado" | "cambiado";
  mas: number;
  menos: number;
  lineas: Linea[];
};

export function leerCambio(diferencia: string): ArchivoCambiado[] {
  const archivos: ArchivoCambiado[] = [];
  let actual: ArchivoCambiado | undefined;
  let dentro = false;
  const agregar = (tipo: Linea["tipo"], texto: string) => actual?.lineas.push({ tipo, texto });
  for (const linea of diferencia.split("\n")) {
    if (linea.startsWith("diff --git ")) {
      // Sin cambios de nombre, las dos rutas son iguales: `a/X b/X`, a veces entre comillas.
      const par = linea.slice(11).replaceAll('"', "");
      const ruta = par.slice((par.length + 1) / 2 + 2);
      actual = { ruta, accion: "cambiado", mas: 0, menos: 0, lineas: [] };
      archivos.push(actual);
      dentro = false;
    } else if (!actual) continue;
    else if (linea.startsWith("@@")) {
      dentro = true;
      agregar("corte", linea.replace(/^@@ -\S+ \+(\d+)\S* @@.*$/, "Desde la línea $1"));
    } else if (dentro && linea.startsWith("+")) {
      actual.mas++;
      agregar("mas", linea.slice(1));
    } else if (dentro && linea.startsWith("-")) {
      actual.menos++;
      agregar("menos", linea.slice(1));
    } else if (dentro && linea.startsWith(" ")) agregar("igual", linea.slice(1));
    else if (linea.startsWith("new file")) {
      actual.accion = "nuevo";
      if (!linea.endsWith("100644")) agregar("corte", `Permisos especiales: ${linea.slice(14)}`);
    } else if (linea.startsWith("deleted file")) actual.accion = "borrado";
    else if (linea.startsWith("new mode")) agregar("corte", `Cambia sus permisos a ${linea.slice(9)}`);
    else if (linea.startsWith("Binary files")) agregar("corte", "Archivo binario: no se puede mostrar");
  }
  return archivos;
}
