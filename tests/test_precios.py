"""Los precios del generador siguen las fuentes de docs/investigacion-precios.md (config/precios.json)."""
import collections
import csv
import json
import re
import subprocess
import sys

import openpyxl
import pytest

from conftest import RAIZ

PRECIOS = json.loads((RAIZ / "config/precios.json").read_text(encoding="utf-8"))
ALIAS = {"Fredom": "Freedom", "EXPLORER ": "Explorer", "vendela": "Vendela", "Mondal": "Mondial"}
# escrito aparte del generador, a proposito: si alguien cambia la configuracion, la prueba avisa
TESIS = {"san_valentin": 0.46, "dia_mujer": 0.36, "dia_madre": 0.33, "difuntos": 0.30, "no_festivo": 0.25}
FACTOR = {"2024": 1.025, "2025": 1.013, "2026": 1.013}


def epoca(fecha):
    d = fecha[5:]
    if "01-14" <= d <= "02-14": return "san_valentin"
    if "02-15" <= d <= "03-08": return "dia_mujer"
    if "04-20" <= d <= "05-10": return "dia_madre"
    if "10-20" <= d <= "11-02": return "difuntos"
    return "no_festivo"


@pytest.fixture(scope="module")
def salida(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("precios")
    subprocess.run([sys.executable, str(RAIZ / "generador/generar.py")], cwd=carpeta, check=True, stdout=subprocess.DEVNULL)
    return carpeta / "salida"


def leer(salida, tabla):
    with open(salida / "csv" / f"{tabla}.csv", encoding="utf-8", newline="") as h:
        return list(csv.DictReader(h))


@pytest.fixture(scope="module")
def ventas(salida):
    """Lineas de facturas emitidas: (fecha, variedad oficial, largo, tallos, precio)."""
    nombres = {r["id"]: ALIAS.get(r["nombre"], r["nombre"]) for r in leer(salida, "variedades")}
    facturas = {r["id"]: r for r in leer(salida, "facturas") if r["estado"] == "emitida"}
    return [(facturas[l["factura_id"]]["fecha"], nombres[l["variedad_id"]], int(l["largo_cm"]), int(l["cantidad"]),
             float(l["precio_unitario"])) for l in leer(salida, "factura_lineas") if l["factura_id"] in facturas]


def promedios(ventas, clave):
    s = collections.defaultdict(lambda: [0, 0])
    for v in ventas:
        s[clave(v)][0] += v[3] * v[4]
        s[clave(v)][1] += v[3]
    return {k: dinero / tallos for k, (dinero, tallos) in s.items()}


def test_cada_epoca_da_el_precio_de_la_tesis(ventas):
    p = promedios(ventas, lambda v: (v[0][:4], epoca(v[0])))
    assert len(p) == 15                                        # 3 anios x 5 epocas
    for (anio, e), precio in p.items():
        assert precio == pytest.approx(TESIS[e] * FACTOR[anio], rel=0.03), (anio, e)


def test_explorer_mas_que_mondial_mas_que_freedom(ventas):
    p = promedios(ventas, lambda v: (epoca(v[0]), v[2], v[1]))
    for e in TESIS:
        for largo in (40, 50, 60, 70):
            assert p[e, largo, "Explorer"] > p[e, largo, "Mondial"] > p[e, largo, "Freedom"], (e, largo)


def test_mas_largo_vale_mas(ventas):
    p = promedios(ventas, lambda v: (epoca(v[0]), v[1], v[2]))
    for e in TESIS:
        for v in PRECIOS["factor_variedad"]:
            assert p[e, v, 40] < p[e, v, 50] < p[e, v, 60] < p[e, v, 70], (e, v)


def test_total_de_factura_es_la_suma_de_sus_lineas(salida):
    suma = collections.Counter()
    for l in leer(salida, "factura_lineas"):
        assert float(l["base"]) == pytest.approx(int(l["cantidad"]) * float(l["precio_unitario"]), abs=0.0051)
        suma[l["factura_id"]] += round(float(l["base"]) * 100)
    for f in leer(salida, "facturas"):
        assert round(float(f["total"]) * 100) == round(float(f["subtotal"]) * 100) == suma[f["id"]], f["numero"]


def test_pedido_y_factura_tienen_el_mismo_precio(salida):
    precios = lambda t, c: [r[c] for r in leer(salida, t)]
    assert precios("pedido_lineas", "precio_tallo") == precios("factura_lineas", "precio_unitario")


def test_sin_efecto_por_recargo_ni_por_cliente(salida, ventas):
    """Antes y despues del recargo de EE. UU. (7-ago-2025), y entre paises, el precio relativo es el mismo."""
    rel = lambda v: PRECIOS["factor_largo"][str(v[2])] * PRECIOS["factor_variedad"][v[1]]
    en_2025 = [(*v[:4], v[4] / rel(v) / PRECIOS["indice_mes_no_festivo"][str(int(v[0][5:7]))])
               for v in ventas if v[0][:4] == "2025" and epoca(v[0]) == "no_festivo"]
    p = promedios(en_2025, lambda v: v[0] >= "2025-08-07")
    assert p[True] == pytest.approx(p[False], rel=0.01)
    paises = {c["id"]: c["pais"] for c in leer(salida, "clientes")}
    facturas = {f["id"]: f for f in leer(salida, "facturas")}
    nombres = {r["id"]: ALIAS.get(r["nombre"], r["nombre"]) for r in leer(salida, "variedades")}
    por_pais = collections.defaultdict(list)
    for l in leer(salida, "factura_lineas"):
        f = facturas[l["factura_id"]]
        if f["fecha"][:4] == "2025" and epoca(f["fecha"]) == "san_valentin":
            por_pais[paises[f["cliente_id"]]].append(float(l["precio_unitario"]) / rel((0, nombres[l["variedad_id"]], l["largo_cm"])))
    medias = [sum(x) / len(x) for x in por_pais.values() if len(x) >= 20]
    assert len(medias) >= 3 and max(medias) / min(medias) < 1.03


def test_lista_de_precios_del_excel(salida):
    filas = list(openpyxl.load_workbook(salida / "excel/precios.xlsx").active.iter_rows(values_only=True))[1:]
    assert {f[1] for f in filas} == {40, 50, 60, 70} and all(0.1 < f[2] < 0.5 for f in filas)


def test_la_configuracion_coincide_con_el_documento():
    """Cada valor usado esta en docs/investigacion-precios.md, y lo que no tiene dato vale 1."""
    doc = (RAIZ / "docs/investigacion-precios.md").read_text(encoding="utf-8").replace(",", ".")
    numeros = {float(x) for x in re.findall(r"\d+\.\d+", doc)}
    for grupo in ("precio_epoca", "factor_anio", "indice_mes_no_festivo", "factor_largo", "factor_variedad"):
        for nombre, valor in PRECIOS[grupo].items():
            assert valor in numeros, (grupo, nombre)
    assert all(PRECIOS["factor_variedad"][v] == 1 for v in PRECIOS["variedades_sin_dato"])
    assert "sin dato" in doc
