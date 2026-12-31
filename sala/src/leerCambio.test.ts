import { expect, it } from "vitest";
import { leerCambio } from "./leerCambio";

const ejemplo = `diff --git a/src/a b.py b/src/a b.py
index 111..222 100644
--- a/src/a b.py
+++ b/src/a b.py
@@ -1,2 +10,3 @@ def x():
 igual
--- vieja
+++ nueva
+otra
\\ No newline at end of file
diff --git a/x.sh b/x.sh
new file mode 100755
index 000..333
--- /dev/null
+++ b/x.sh
@@ -0,0 +1 @@
+hola
diff --git a/logo.png b/logo.png
deleted file mode 100644
Binary files a/logo.png and /dev/null differ
`;

it("separa el cambio por archivo y cuenta líneas", () => {
  const [a, b, c] = leerCambio(ejemplo);
  expect(a).toMatchObject({ ruta: "src/a b.py", accion: "cambiado", mas: 2, menos: 1 });
  expect(a?.lineas.map((x) => x.tipo)).toEqual(["corte", "igual", "menos", "mas", "mas"]);
  expect(a?.lineas[0]?.texto).toBe("Desde la línea 10");
  expect(a?.lineas[2]?.texto).toBe("-- vieja");
  expect(b).toMatchObject({ ruta: "x.sh", accion: "nuevo", mas: 1 });
  expect(b?.lineas[0]?.texto).toContain("100755");
  expect(c).toMatchObject({ ruta: "logo.png", accion: "borrado" });
  expect(c?.lineas[0]?.texto).toContain("binario");
});

it("sin cambio no hay archivos", () => expect(leerCambio("")).toEqual([]));
