"""Arma el .zip para cambiar los precios desde CloudShell. No lleva claves.

Uso: python sql/paquete_precios.py <salida con precios anteriores> <salida con precios nuevos> <archivo.zip>
Las dos carpetas son salidas de generador/generar.py; deben ser iguales en todo menos en los precios.
"""
import csv
import io
import pathlib
import sys
import zipfile

AQUI = pathlib.Path(__file__).resolve().parent
PRECIOS = {"pedido_lineas": ["precio_tallo"], "factura_lineas": ["precio_unitario", "base"], "facturas": ["subtotal", "total"]}


def leer(carpeta, tabla):
    with open(pathlib.Path(carpeta) / "csv" / f"{tabla}.csv", encoding="utf-8", newline="") as h:
        return {f["id"]: f for f in csv.DictReader(h)}


def armar(antes, despues, destino):
    """Devuelve {tabla: filas que cambian de precio}."""
    cambian = {}
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for t, cols in PRECIOS.items():
            a, d = leer(antes, t), leer(despues, t)
            sin_precio = lambda f: {k: v for k, v in f.items() if k not in cols}
            if a.keys() != d.keys() or any(sin_precio(a[i]) != sin_precio(d[i]) for i in a):
                raise RuntimeError(f"{t}: las dos carpetas difieren en algo que no es precio")
            texto = io.StringIO()
            w = csv.writer(texto, lineterminator="\n")
            w.writerow(["id", *[f"{c}_{lado}" for c in cols for lado in ("anterior", "nuevo")]])
            w.writerows([i, *[x[i][c] for c in cols for x in (a, d)]] for i in a)
            z.writestr(f"precios/{t}.csv", texto.getvalue())
            cambian[t] = sum(any(float(a[i][c]) != float(d[i][c]) for c in cols) for i in a)
        for s in ("actualizar_precios.py", "recargar_cosecha.py"):
            z.write(AQUI / s, f"sql/{s}")
    return cambian


if __name__ == "__main__":
    cambian = armar(*sys.argv[1:4])
    print(cambian, "total:", sum(cambian.values()))
