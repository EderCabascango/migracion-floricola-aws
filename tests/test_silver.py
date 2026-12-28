"""Corre silver completo en local (Parquet en vez de Iceberg) sobre datos generados."""
import csv
import datetime as dt
import pathlib
import runpy
import subprocess
import sys

import openpyxl
import pytest
from pyspark.sql import SparkSession

RAIZ = pathlib.Path(__file__).parents[1]
TABLAS = ["variedades", "productos", "clientes", "motivos_devolucion", "cultivos", "recepciones",
          "recepcion_lineas", "lotes", "recepcion_devoluciones", "pedidos", "pedido_lineas",
          "facturas", "factura_lineas"]


@pytest.fixture(scope="module")
def lake(tmp_path_factory):
    base = tmp_path_factory.mktemp("lake")
    origen = base / "origen"
    origen.mkdir()
    subprocess.run([sys.executable, str(RAIZ / "generador/generar.py")], cwd=origen, check=True)
    spark = (SparkSession.builder.master("local[2]").config("spark.ui.enabled", "false")
             .config("spark.sql.shuffle.partitions", "4").getOrCreate())
    for t in TABLAS:
        spark.read.csv(str(origen / f"salida/csv/{t}.csv"), header=True, inferSchema=True) \
            .write.parquet(f"{base}/bronze/erp/{t}/fecha_carga=2026-12-24")
    spark.createDataFrame([], "seq long, tabla string, operacion string, fila_id string, datos string") \
        .write.parquet(f"{base}/bronze/cdc/fecha_carga=2026-12-24")
    for archivo in (origen / "salida/excel").glob("*.xlsx"):
        tipo = archivo.stem.split("_")[0]
        destino = base / "bronze/excel_csv" / tipo / "x"
        destino.mkdir(parents=True, exist_ok=True)
        with open(destino / f"{archivo.stem}.csv", "w", newline="") as h:
            w = csv.writer(h)
            for fila in openpyxl.load_workbook(archivo, read_only=True).active.iter_rows(values_only=True):
                w.writerow([v.date().isoformat() if isinstance(v, dt.datetime) else v for v in fila])
    # una fila mala a proposito: debe terminar en cuarentena, no en silver
    with open(base / "bronze/excel_csv/cosecha/x/mala.csv", "w", newline="") as h:
        csv.writer(h).writerows([["Fecha", "Finca", "Variedad", "Largo", "Tallos"],
                                 ["ayer", "Cultivo Demo 1", "Freedom", "50", "-5"]])
    return spark, str(base)


def correr(monkeypatch, base, *extra):
    monkeypatch.setattr(sys, "argv", ["silver.py", "--base", base, *extra])
    runpy.run_path(str(RAIZ / "glue/silver.py"))


def calidad(spark, base):
    return {r["tabla"]: r for r in spark.read.parquet(f"{base}/silver/calidad").collect()}


def test_por_defecto_no_se_pierde_ninguna_fila_repetida(lake, monkeypatch):
    spark, base = lake
    correr(monkeypatch, base)
    c = calidad(spark, base)
    assert all(r["cuadra"] for r in c.values())
    assert c["excel_cosecha"]["cuarentena"] == 1          # solo la fila mala
    assert c["excel_mermas"]["cuarentena"] == 0
    cosecha = spark.read.parquet(f"{base}/silver/excel_cosecha")
    assert cosecha.where("posible_duplicado").count() > 0
    assert cosecha.count() >= c["recepcion_lineas"]["validas"]
    assert c["clientes"]["unificadas"] == 6 and c["variedades"]["unificadas"] == 4
    motivo = spark.read.parquet(f"{base}/silver/cuarentena").first()["motivo"]
    assert "fecha_ilegible" in motivo and "tallos_no_valido" in motivo


def test_apartar_duplicados_pierde_cosecha_real(lake, monkeypatch):
    """Documenta por que no es la regla por defecto."""
    spark, base = lake
    correr(monkeypatch, base, "--duplicados", "apartar")
    c = calidad(spark, base)
    assert c["excel_cosecha"]["validas"] < c["recepcion_lineas"]["validas"]
