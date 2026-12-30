"""Gold: cada regla con una silver pequena hecha a mano, y las cifras de control con todos los datos generados."""
import datetime as dt
import json
import pathlib
import runpy
import shutil
import sys

import pytest

from conftest import RAIZ

D = dt.date
HOY = D(2026, 12, 23)     # ultima fecha con ventas de la silver pequena
ESQUEMAS = {
    "variedades": "id string, nombre string",
    "clientes": "id string, nombre string, pais string, pais_original string",
    "cultivos": "id string, codigo string, nombre string, es_propio boolean",
    "motivos_devolucion": "id string, nombre string",
    "facturas": "id string, numero string, cliente_id string, fecha date, estado string",
    "factura_lineas": "id string, factura_id string, variedad_id string, largo_cm int, cantidad int, "
                      "precio_unitario double, base double",
    "recepciones": "id string, fecha date, cultivo_id string, estado string",
    "recepcion_lineas": "id string, recepcion_id string, variedad_id string, largo_cm int, tallos_totales int, "
                        "tallos_exportacion int, tallos_nacional int",
    "recepcion_devoluciones": "id string, linea_id string, motivo_id string, tallos int",
    "pedidos": "id string, numero int, cliente_id string, fecha_pedido date, fecha_despacho date, estado string",
}


class Silver:
    """Silver minima y valida; cada prueba le agrega o le dana lo que necesita."""
    def __init__(self, spark, base):
        self.spark, self.base = spark, base
        self.t = {t: [] for t in ESQUEMAS}
        self.t["variedades"] = [("v1", "Freedom"), ("v2", "Mondial")]
        self.t["clientes"] = [("c1", "Uno", "Canadá", "Canada"), ("c2", "Dos", "Rusia", "Rusia")]
        self.t["cultivos"] = [("k1", "C1", "Finca 1", True)]
        self.t["motivos_devolucion"] = [("m1", "Botritis")]
        self.t["recepciones"] = [("r1", D(2024, 1, 2), "k1", "cerrada")]
        self.t["recepcion_lineas"] = [("rl1", "r1", "v1", 50, 100_100, 100_000, 100), ("rl2", "r1", "v2", 50, 100_000, 100_000, 0)]
        self.t["recepcion_devoluciones"] = [("d1", "rl1", "m1", 100)]
        self.t["pedidos"] = [("p1", 1, "c1", D(2026, 12, 20), HOY, "despachado")]
        self.facturar("c1", HOY, 100)

    def facturar(self, cliente, fecha, tallos, variedad="v1", estado="emitida", precio=1.0):
        n = len(self.t["facturas"]) + 1
        self.t["facturas"].append((f"f{n}", f"001-{n}", cliente, fecha, estado))
        self.t["factura_lineas"].append((f"fl{n}", f"f{n}", variedad, 50, tallos, precio, tallos * precio))

    def correr(self, monkeypatch, config=RAIZ / "config/negocio.json"):
        for t, filas in self.t.items():
            self.spark.createDataFrame(filas, ESQUEMAS[t]).write.mode("overwrite").parquet(f"{self.base}/silver/{t}")
        correr_gold(monkeypatch, self.base, config)

    def gold(self, tabla):
        return self.spark.read.parquet(f"{self.base}/gold/{tabla}").collect()


def correr_gold(monkeypatch, base, config=RAIZ / "config/negocio.json"):
    monkeypatch.setattr(sys, "argv", ["gold.py", "--base", str(base), "--config", str(config), "--sql", str(RAIZ / "sql/gold")])
    runpy.run_path(str(RAIZ / "glue/gold.py"))


@pytest.fixture
def silver(spark, tmp_path):
    return Silver(spark, tmp_path)


# ---------- reglas ----------
def test_gold_no_depende_de_los_parametros_de_spark_sql(silver, monkeypatch):
    """En Glue 6.0 la extension de Iceberg los descarta: fallo asi la primera corrida en AWS (UNBOUND_SQL_PARAMETER)."""
    clase = type(silver.spark)
    original = clase.sql
    monkeypatch.setattr(clase, "sql", lambda self, consulta, *_, **__: original(self, consulta))
    silver.correr(monkeypatch)
    assert len(silver.gold("resumen_clientes")) == 2


def test_fecha_de_temporada_mal_escrita_detiene_gold(silver, monkeypatch, tmp_path):
    malo = json.loads((RAIZ / "config/negocio.json").read_text(encoding="utf-8"))
    malo["san_valentin"]["inicio"] = "01-14' or '1'='1"
    (tmp_path / "malo.json").write_text(json.dumps(malo), encoding="utf-8")
    with pytest.raises(RuntimeError):
        silver.correr(monkeypatch, tmp_path / "malo.json")


def test_la_factura_anulada_no_es_venta_y_se_conserva_aparte(silver, monkeypatch):
    silver.facturar("c2", HOY, 40, estado="anulada")
    silver.correr(monkeypatch)
    assert [(r["cliente_id"], r["tallos"]) for r in silver.gold("fact_ventas")] == [("c1", 100)]
    assert [(r["cliente_id"], r["tallos"], float(r["monto"])) for r in silver.gold("fact_anuladas")] == [("c2", 40, 40.0)]


def test_san_valentin_incluye_los_dos_extremos(silver, monkeypatch):
    silver.correr(monkeypatch)
    en_2025 = sorted(r["fecha"] for r in silver.gold("dim_fecha") if r["temporada"] == "San Valentín" and r["anio"] == 2025)
    assert (en_2025[0], en_2025[-1], len(en_2025)) == (D(2025, 1, 14), D(2025, 2, 14), 32)
    fechas = [r["fecha"] for r in silver.gold("dim_fecha")]
    assert (min(fechas), max(fechas), len(fechas)) == (D(2024, 1, 1), D(2026, 12, 31), 1096)   # sin dias faltantes


def test_reglas_en_la_configuracion_no_en_el_codigo(silver, monkeypatch, tmp_path):
    negocio = json.loads((RAIZ / "config/negocio.json").read_text(encoding="utf-8"))
    negocio["san_valentin"] = {"inicio": "02-01", "fin": "02-10"}
    negocio["clientes"]["umbral_baja"] = 0.5
    otra = tmp_path / "otra.json"
    otra.write_text(json.dumps(negocio), encoding="utf-8")
    silver.facturar("c1", D(2025, 6, 1), 150)              # cae 33 %: con umbral de 50 % no es baja
    silver.correr(monkeypatch, otra)
    assert sum(r["temporada"] == "San Valentín" for r in silver.gold("dim_fecha")) == 30
    assert {r["cliente_id"]: r["estado"] for r in silver.gold("resumen_clientes")}["c1"] == "estable"


def test_estado_de_cada_cliente(silver, monkeypatch):
    antes, ahora = D(2025, 6, 1), D(2026, 6, 1)
    casos = {   # cliente: ({fecha: tallos}, estado)
        "cae_20":      ({antes: 1000, ahora: 800}, "baja"),          # justo el 20 %
        "cae_19_9":    ({antes: 1000, ahora: 801}, "estable"),
        "sube_20":     ({antes: 1000, ahora: 1200}, "sube"),
        "sube_19_9":   ({antes: 1000, ahora: 1199}, "estable"),
        "dejo":        ({antes: 1000}, "baja"),                      # dejo de comprar
        "nuevo":       ({ahora: 500}, "nuevo"),
        "limite_ayer": ({D(2025, 12, 23): 1000}, "baja"),            # ultimo dia del periodo anterior
        "limite_hoy":  ({D(2025, 12, 24): 1000}, "nuevo"),           # primer dia del periodo actual
        "muy_antes":   ({D(2024, 12, 23): 1000, ahora: 10}, "nuevo"),   # fuera de los 24 meses
        "borde_antes": ({D(2024, 12, 24): 1000, ahora: 10}, "baja"),    # primer dia del periodo anterior
    }
    for c, (compras, _) in casos.items():
        silver.t["clientes"].append((c, c, "Rusia", "Rusia"))
        for fecha, tallos in compras.items():
            silver.facturar(c, fecha, tallos)
    silver.facturar("dejo", ahora, 5000, estado="anulada")           # una anulada no lo rescata
    silver.correr(monkeypatch)
    resumen = {r["cliente_id"]: r for r in silver.gold("resumen_clientes")}
    assert {c: resumen[c]["estado"] for c in casos} == {c: e for c, (_, e) in casos.items()}
    assert float(resumen["dejo"]["variacion_pct"]) == -100 and resumen["nuevo"]["variacion_pct"] is None
    assert {r["periodo_hasta"] for r in resumen.values()} == {HOY}   # desde la ultima venta, no desde hoy


def test_el_estado_se_mide_en_tallos_no_en_dinero(silver, monkeypatch):
    antes, ahora = D(2025, 6, 1), D(2026, 6, 1)
    silver.t["clientes"] += [("menos_tallos", "a", "Rusia", "Rusia"), ("menos_dinero", "b", "Rusia", "Rusia")]
    silver.facturar("menos_tallos", antes, 1000, precio=0.25); silver.facturar("menos_tallos", ahora, 700, precio=0.50)
    silver.facturar("menos_dinero", antes, 1000, precio=0.50); silver.facturar("menos_dinero", ahora, 1000, precio=0.25)
    silver.correr(monkeypatch)
    r = {r["cliente_id"]: r for r in silver.gold("resumen_clientes")}
    assert r["menos_tallos"]["estado"] == "baja" and r["menos_dinero"]["estado"] == "estable"
    assert [float(r["menos_dinero"][c]) for c in ("venta_finca_anterior", "venta_finca_actual")] == [500, 250]


def proyeccion(silver, monkeypatch, *ventas):
    silver.t["facturas"], silver.t["factura_lineas"] = [], []
    for fecha, tallos in ventas:
        silver.facturar("c1", fecha, tallos)
    silver.facturar("c1", ventas[-1][0], 700, estado="anulada")
    silver.correr(monkeypatch)
    return {r["variedad_id"]: r for r in silver.gold("proy_san_valentin")}


TRES_TEMPORADAS = ((D(2024, 1, 2), 50), (D(2024, 2, 1), 100), (D(2024, 6, 30), 850), (D(2024, 7, 1), 9999),
                   (D(2025, 1, 14), 300), (D(2025, 1, 13), 999), (D(2026, 2, 14), 1000), (D(2026, 6, 30), 3000))


def test_proyeccion_con_numeros_a_mano(silver, monkeypatch):
    """Hasta el 30 de junio: 1000 en 2024 y 4000 en 2026, g = 2. Lo vendido despues de esa fecha en 2024 no cuenta."""
    p = proyeccion(silver, monkeypatch, *TRES_TEMPORADAS)
    v1 = p["v1"]
    assert v1["crecimiento_anual"] == pytest.approx(2)
    assert [v1[f"anio_{n}"] for n in (1, 2, 3)] == [2024, 2025, 2026]
    assert [float(v1[f"segun_{n}"]) for n in (1, 2, 3)] == [800, 1200, 2000]      # 100*8, 300*4, 1000*2
    assert (v1["tallos_esperados"], v1["tallos_minimo"], v1["tallos_maximo"]) == (1333, 800, 2000)
    assert v1["temporada"] == 2027 and "solo 3 temporadas" in v1["nota"]
    assert p["v2"]["tallos_esperados"] == 0                # sin ventas en temporada: aparece, con cero


def test_temporada_incompleta_no_cuenta(silver, monkeypatch):
    """Con ventas hasta el 13-feb-2027 esa temporada no ha terminado: todo queda igual, tambien g (2026 con su propio corte)."""
    v1 = proyeccion(silver, monkeypatch, *TRES_TEMPORADAS, (D(2027, 2, 13), 5000))["v1"]
    assert [v1[f"anio_{n}"] for n in (1, 2, 3)] == [2024, 2025, 2026] and v1["temporada"] == 2027
    assert v1["crecimiento_anual"] == pytest.approx(2) and v1["tallos_esperados"] == 1333


def test_temporada_nueva_completa_desplaza_a_la_mas_antigua(silver, monkeypatch):
    v1 = proyeccion(silver, monkeypatch, *TRES_TEMPORADAS, (D(2027, 2, 14), 5000))["v1"]
    assert [v1[f"anio_{n}"] for n in (1, 2, 3)] == [2025, 2026, 2027] and v1["temporada"] == 2028
    assert v1["crecimiento_anual"] == pytest.approx((5000 / 1299) ** 0.5)          # 1 ene a 14 feb: 5000 contra 300 + 999


def test_sin_tres_temporadas_completas_no_hay_proyeccion(silver, monkeypatch):
    """La primera temporada empezo sin registros (ventas desde el 20-ene-2024): quedan dos y no se inventa un numero."""
    v1 = proyeccion(silver, monkeypatch, (D(2024, 1, 20), 100), (D(2025, 2, 1), 300), (D(2026, 3, 1), 1000))["v1"]
    assert v1["temporadas_usadas"] == 2 and v1["tallos_esperados"] is None and "hacen falta 3" in v1["nota"]


def test_pedidos_con_dias_y_anulados(silver, monkeypatch):
    silver.t["pedidos"] += [("p2", 2, "c2", D(2023, 12, 28), D(2024, 1, 2), "despachado"), ("p3", 3, "c2", D(2026, 1, 1), D(2026, 1, 9), "anulado")]
    silver.correr(monkeypatch)
    assert {r["pedido_id"]: (r["dias_despacho"], r["estado"]) for r in silver.gold("fact_pedidos")} == {
        "p1": (3, "despachado"), "p2": (5, "despachado"), "p3": (None, "anulado")}
    assert min(r["fecha"] for r in silver.gold("dim_fecha")) == D(2023, 1, 1)       # cubre pedidos tomados en 2023


def test_los_sql_no_tienen_anios_fijos():
    import re
    for archivo in (RAIZ / "sql/gold").glob("*.sql"):
        assert not re.search(r"\b20\d\d\b", archivo.read_text(encoding="utf-8")), archivo.name


def test_recepcion_anulada_no_es_cosecha(silver, monkeypatch):
    silver.t["recepciones"].append(("r2", D(2024, 1, 3), "k1", "anulada"))
    silver.t["recepcion_lineas"].append(("rl3", "r2", "v1", 50, 60, 50, 10))
    silver.t["recepcion_devoluciones"].append(("d2", "rl3", "m1", 10))
    silver.correr(monkeypatch)
    assert {r["recepcion_linea_id"] for r in silver.gold("fact_cosecha")} == {"rl1", "rl2"}
    assert [r["devolucion_id"] for r in silver.gold("fact_rechazo")] == ["d1"]


# ---------- el job falla y no escribe nada ----------
def danar(tabla, fila):
    return lambda s: s.t[tabla].append(fila)


@pytest.mark.parametrize("dano, mensaje", [
    (danar("factura_lineas", ("fl1", "f1", "v1", 50, 1, 1.0, 1.0)), "fact_ventas: 1 claves repetidas"),
    (danar("clientes", ("c1", "Uno bis", "Rusia", "Rusia")), "dim_cliente: 1 claves repetidas"),
    (lambda s: s.facturar("fantasma", HOY, 1), "fact_ventas: 1 filas sin dim_cliente"),
    (lambda s: s.facturar("c1", HOY, 1, variedad=None), "fact_ventas: 1 filas sin dim_variedad"),
    (danar("recepcion_devoluciones", ("d2", "rl1", "nadie", 1)), "fact_rechazo: 1 filas sin dim_motivo"),
    (danar("recepciones", ("r2", D(2024, 1, 2), "nadie", "cerrada")), None),            # sin lineas: no afecta
    (danar("factura_lineas", ("huerfana", "sin_factura", "v1", 50, 1, 1.0, 1.0)), "no coincide con silver: ventas"),
    (lambda s: s.facturar("c1", HOY, 5, estado="borrador"), "no coincide con silver: ventas"),   # estado desconocido
    (danar("recepcion_lineas", ("rl9", "sin_recepcion", "v1", 50, 5, 5, 0)), "no coincide con silver: cosecha"),
    (danar("recepcion_devoluciones", ("d2", "sin_linea", "m1", 1)), "no coincide con silver: rechazo"),
    (danar("pedidos", ("p1", 1, "c1", HOY, HOY, "despachado")), "fact_pedidos: 1 claves repetidas"),
    (danar("pedidos", ("p2", 2, "fantasma", HOY, HOY, "despachado")), "fact_pedidos: 1 filas sin dim_cliente"),
    (danar("pedidos", ("p2", 2, "c1", None, HOY, "despachado")), "fact_pedidos: 1 filas sin dim_fecha"),
    (lambda s: s.facturar("c1", HOY, 100_001, variedad="v2"), "variedad v2 vende 100001 tallos y cosecha 100000"),
    (lambda s: (s.t["variedades"].append(("v3", "Sin cosecha")), s.facturar("c1", HOY, 1, variedad="v3")), "variedad v3 vende 1"),
])
def test_el_job_falla_y_no_escribe(silver, monkeypatch, dano, mensaje):
    dano(silver)
    if mensaje is None:
        silver.correr(monkeypatch)
        assert (pathlib.Path(silver.base) / "gold").exists()
        return
    with pytest.raises(RuntimeError, match=mensaje):
        silver.correr(monkeypatch)
    assert not (pathlib.Path(silver.base) / "gold").exists()


# ---------- todos los datos generados + los 4 cambios del CDC que hay en AWS ----------
def preparar_como_en_aws(spark, original, base):
    """Copia el lake generado y le agrega los 4 cambios del CDC de AWS: 3 facturas anuladas y 1 cliente a 'Canadá'."""
    for carpeta in ("bronze", "config"):
        shutil.copytree(original / carpeta, base / carpeta)
    (base / "bronze/excel_csv/cosecha/fecha_carga=2026-12-24/mala.csv").unlink()
    a_json = lambda r, **nuevo: json.dumps({**r.asDict(), **nuevo}, default=lambda x: x.isoformat())
    leer = lambda t, donde: spark.read.parquet(f"{base}/bronze/erp/{t}").drop("fecha_carga").where(donde).collect()
    cambios = [("facturas", r["id"], a_json(r, estado="anulada")) for r in leer("facturas", "secuencial in (5130, 5131, 5133)")]
    cambios += [("clientes", r["id"], a_json(r, pais="Canadá")) for r in leer("clientes", "nombre = 'Cliente Demo 36'")]
    assert len(cambios) == 4
    spark.createDataFrame([(n, t, "UPDATE", i, d) for n, (t, i, d) in enumerate(cambios, 1)],
                          "seq long, tabla string, operacion string, fila_id string, datos string") \
        .write.mode("append").parquet(f"{base}/bronze/cdc/fecha_carga=2026-12-24")


@pytest.fixture(scope="module")
def completo(lake_original, tmp_path_factory):
    spark, original, _ = lake_original
    base = tmp_path_factory.mktemp("completo")
    preparar_como_en_aws(spark, original, base)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys, "argv", ["silver.py", "--base", str(base)])
        runpy.run_path(str(RAIZ / "glue/silver.py"))
        correr_gold(mp, base, base / "config/negocio.json")
    for t in (base / "gold").iterdir():
        spark.read.parquet(str(t)).createOrReplaceTempView(t.name)
    return spark


def test_cifras_de_control(completo):
    una = lambda sql: tuple(completo.sql(sql).first())
    assert una("select sum(tallos), count(distinct factura_id) from fact_ventas") == (5_804_625, 4976)
    assert una("select count(distinct factura_id) from fact_anuladas") == (157,)
    assert una("select count(*), sum(tallos_totales), sum(tallos_exportables), sum(tallos_rechazados) from fact_cosecha") \
        == (6678, 6_495_164, 6_162_419, 332_745)
    assert una("select count(*), sum(tallos) from fact_rechazo") == (6667, 332_745)
    assert una("select count(*), count_if(pais = 'Canadá'), count_if(pais = 'Por revisar') from dim_cliente") == (40, 11, 0)
    assert una("select count(*), count_if(estado = 'anulado'), round(avg(dias_despacho), 1) from fact_pedidos") == (5133, 154, 6.0)
    assert {r[0]: r[1] for r in completo.sql("select estado, count(*) from resumen_clientes group by estado").collect()} \
        == {"baja": 6, "estable": 21, "sube": 9, "nuevo": 4}
    assert una("select sum(tallos_1), sum(tallos_2), sum(tallos_3), max(temporada) from proy_san_valentin") \
        == (390_250, 548_475, 529_100, 2027)
    assert una("select max(crecimiento_anual) from proy_san_valentin")[0] == pytest.approx(1.1282, abs=0.00005)


def test_consultas_del_gerente(completo):
    """Todas corren y devuelven filas; el total de San Valentin da el rango aprobado."""
    archivos = sorted((RAIZ / "sql/consultas").glob("*.sql"))
    respuestas = {a.stem: completo.sql(a.read_text(encoding="utf-8")).collect() for a in archivos}
    assert len(respuestas) == 12 and all(respuestas.values())
    total = respuestas["7b_san_valentin_total"][0]
    assert [int(x) for x in total] == [2027, 560_345, 618_442, 698_070, 3]
    assert sum(r["clientes"] for r in respuestas["3a_venta_por_pais"]) <= 40
    for r in respuestas["9_cambio_de_ventas"]:             # las tres partes suman el cambio
        assert float(r["por_tallos"] + r["por_precio"] + r["por_mezcla"]) == pytest.approx(float(r["cambio"]), abs=0.02)
    assert [r["anio"] for r in respuestas["9_cambio_de_ventas"]] == [2025, 2026]
    assert all(0.1 < r["precio_promedio_por_tallo"] < 0.8 for r in respuestas["8_precio_por_mes_y_variedad"])
