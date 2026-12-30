"""La cosecha del generador cubre las ventas. Corre generar.py en una carpeta temporal."""
import collections
import csv
import datetime as dt
import hashlib
import json
import pathlib
import subprocess
import sys

import openpyxl
import pytest

RAIZ = pathlib.Path(__file__).parents[1]
HUELLAS = json.loads((RAIZ / "tests/huellas_generador.json").read_text(encoding="utf-8"))
# variedades oficiales y sus versiones mal escritas a proposito (nombre exacto, como en el generador)
OFICIALES = {"Freedom", "Explorer", "Vendela", "Mondial", "Pink Floyd", "High & Magic"}
ALIAS = {"Fredom": "Freedom", "EXPLORER ": "Explorer", "vendela": "Vendela", "Mondal": "Mondial"}
FORMATOS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%y")


@pytest.fixture(scope="module")
def salida(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("generador")
    subprocess.run([sys.executable, str(RAIZ / "generador/generar.py")], cwd=carpeta, check=True,
                   stdout=subprocess.DEVNULL)
    return carpeta / "salida"


def leer(salida, tabla):
    with open(salida / "csv" / f"{tabla}.csv", encoding="utf-8", newline="") as h:
        return list(csv.DictReader(h))


def canonicas(salida):
    """id de variedad escrita -> id oficial."""
    filas = leer(salida, "variedades")
    oficial_id = {r["nombre"]: r["id"] for r in filas if r["nombre"] in OFICIALES}
    return {r["id"]: oficial_id[ALIAS.get(r["nombre"], r["nombre"])] for r in filas}


def ventas_emitidas(salida):
    """(variedad oficial, largo, fecha) -> tallos vendidos en facturas emitidas."""
    canon = canonicas(salida)
    facturas = {r["id"]: r for r in leer(salida, "facturas")}
    total = collections.Counter()
    for l in leer(salida, "factura_lineas"):
        f = facturas[l["factura_id"]]
        if f["estado"] == "emitida":
            total[(canon[l["variedad_id"]], int(l["largo_cm"]), dt.date.fromisoformat(f["fecha"]))] += int(l["cantidad"])
    return total


def cosecha_por_dia(salida):
    """(variedad, largo, fecha) -> lineas de recepcion ya con fecha."""
    fechas = {r["id"]: dt.date.fromisoformat(r["fecha"]) for r in leer(salida, "recepciones")}
    return [(r["variedad_id"], int(r["largo_cm"]), fechas[r["recepcion_id"]], int(r["tallos_exportacion"]),
             int(r["tallos_nacional"]), int(r["tallos_totales"])) for r in leer(salida, "recepcion_lineas")]


PRECIO = {"precio_tallo", "precio_unitario", "base", "subtotal", "total"}


def huella(ruta):
    """Huella del contenido sin las columnas de precio."""
    with open(ruta, encoding="utf-8", newline="") as h:
        filas = list(csv.reader(h))
    quedan = [i for i, c in enumerate(filas[0]) if c not in PRECIO]
    return hashlib.sha256("\n".join("|".join(f[i] for i in quedan) for f in filas).encode()).hexdigest()


def test_lo_que_no_es_precio_no_cambia(salida):
    """Clientes, fechas, tallos, estados, cosecha y catalogos: iguales a los de antes de cambiar los precios."""
    assert {r.stem for r in (salida / "csv").glob("*.csv")} == set(HUELLAS)
    for tabla, esperada in HUELLAS.items():
        assert huella(salida / "csv" / f"{tabla}.csv") == esperada, tabla


def test_exportable_acumulado_cubre_lo_vendido(salida):
    cosecha = collections.defaultdict(int)
    for vid, largo, fecha, exp, _, _ in cosecha_por_dia(salida):
        cosecha[(canonicas(salida)[vid], largo, fecha)] += exp
    vendido = ventas_emitidas(salida)
    grupos = {(v, l) for v, l, _ in vendido} | {(v, l) for v, l, _ in cosecha}
    for v, l in grupos:
        dias = sorted({d for (vv, ll, d) in list(vendido) + list(cosecha) if (vv, ll) == (v, l)})
        exp_acum = vend_acum = 0
        for d in dias:
            exp_acum += cosecha.get((v, l, d), 0)
            vend_acum += vendido.get((v, l, d), 0)
            assert exp_acum >= vend_acum, (v, l, d)


def test_venta_sale_de_los_7_dias_previos(salida):
    """Asignacion voraz: cada venta, en orden de fecha, toma la cosecha mas vieja dentro de [f-6, f]."""
    cosecha = collections.defaultdict(lambda: collections.defaultdict(int))
    for vid, largo, fecha, exp, _, _ in cosecha_por_dia(salida):
        cosecha[(canonicas(salida)[vid], largo)][fecha] += exp
    ventas = collections.defaultdict(lambda: collections.defaultdict(int))
    for (v, l, f), q in ventas_emitidas(salida).items():
        ventas[(v, l)][f] += q
    for grupo in ventas:
        lotes = collections.deque()          # [fecha, saldo] en orden de fecha
        for f in sorted(set(cosecha[grupo]) | set(ventas[grupo])):
            lotes.extend([d, s] for d, s in sorted(cosecha[grupo].items()) if d == f)
            while lotes and lotes[0][0] < f - dt.timedelta(days=6):
                lotes.popleft()
            pendiente = ventas[grupo].get(f, 0)
            for lote in lotes:
                if pendiente == 0:
                    break
                tomado = min(lote[1], pendiente)
                lote[1] -= tomado
                pendiente -= tomado
            assert pendiente == 0, (grupo, f)


def test_sobrante_entre_3_y_10_por_ciento(salida):
    exp = sum(r[3] for r in cosecha_por_dia(salida))
    vendido = sum(ventas_emitidas(salida).values())
    sobrante = (exp - vendido) / exp
    assert 0.03 <= sobrante <= 0.10, sobrante


def test_rechazo_cerca_de_5_por_ciento(salida):
    nacional = sum(r[4] for r in cosecha_por_dia(salida))
    total = sum(r[5] for r in cosecha_por_dia(salida))
    assert 0.04 <= nacional / total <= 0.06, nacional / total


def test_rechazo_mas_alto_en_epoca_lluviosa(salida):
    fechas = {r["id"]: dt.date.fromisoformat(r["fecha"]) for r in leer(salida, "recepciones")}
    lluvia, resto = [0, 0], [0, 0]
    for r in leer(salida, "recepcion_lineas"):
        mes = fechas[r["recepcion_id"]].month
        grupo = lluvia if mes in (3, 4, 5) else resto
        grupo[0] += int(r["tallos_nacional"]); grupo[1] += int(r["tallos_totales"])
    assert lluvia[0] / lluvia[1] > resto[0] / resto[1]


def normalizar(valor):
    if isinstance(valor, dt.datetime):
        return valor.date()
    for f in FORMATOS:
        try:
            return dt.datetime.strptime(str(valor), f).date()
        except ValueError:
            pass
    raise ValueError(valor)


def filas_excel(salida, archivo):
    """Filas exactas del Excel, sin las repeticiones que el generador agrega a proposito."""
    hoja = openpyxl.load_workbook(salida / "excel" / archivo, read_only=True).active
    filas = list(hoja.iter_rows(values_only=True))[1:]
    return sorted(set(filas), key=str)


def test_lotes_devoluciones_y_excel_salen_de_la_misma_cosecha(salida):
    lineas = cosecha_por_dia(salida)
    tallos_totales = sum(r[5] for r in lineas)
    lotes = sum(int(r["tallos_iniciales"]) for r in leer(salida, "lotes"))
    assert lotes == sum(r[3] for r in lineas)
    devueltos = sum(int(r["tallos"]) for r in leer(salida, "recepcion_devoluciones"))
    assert devueltos == sum(r[4] for r in lineas)
    cosecha_xl = sum(int(f[4]) for anio in (2024, 2025, 2026) for f in filas_excel(salida, f"cosecha_{anio}.xlsx"))
    assert cosecha_xl == tallos_totales
    mermas_xl = sum(int(f[3]) for anio in (2024, 2025, 2026) for f in filas_excel(salida, f"mermas_{anio}.xlsx"))
    assert mermas_xl == devueltos
