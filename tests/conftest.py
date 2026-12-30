"""Una sola sesion de Spark y un solo lake generado para todas las pruebas."""
import collections
import csv
import datetime as dt
import os
import pathlib
import shutil
import subprocess
import sys

import openpyxl
import pytest
from pyspark.sql import SparkSession

RAIZ = pathlib.Path(__file__).parents[1]
TABLAS = ["variedades", "productos", "clientes", "motivos_devolucion", "cultivos", "recepciones",
          "recepcion_lineas", "lotes", "recepcion_devoluciones", "pedidos", "pedido_lineas",
          "facturas", "factura_lineas"]
CARGA_1, CARGA_2 = "fecha_carga=2026-12-24", "fecha_carga=2026-12-25"
CABECERA_COSECHA = ["Fecha", "Finca", "Variedad", "Largo", "Tallos"]


def escribir_csv(ruta, filas):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "w", newline="", encoding="utf-8") as h:
        csv.writer(h).writerows(filas)


@pytest.fixture(scope="session")
def spark():
    # Spark guarda en memoria el texto del plan de cada consulta. Los de silver son enormes y, al sumarse
    # varias corridas en la misma sesion, agotaban la memoria: se acorta el texto y se guardan pocos.
    sesion = (SparkSession.builder.master("local[2]").config("spark.driver.memory", os.environ.get("MEMORIA_SPARK", "2g"))
              # la misma extension que en Glue: con ella fallo gold en AWS aunque pasaba en local
              .config("spark.sql.extensions", "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
              .config("spark.sql.catalog.lake.cache-enabled", "false")
              .config("spark.ui.enabled", "false").config("spark.ui.showConsoleProgress", "false").config("spark.sql.shuffle.partitions", "4")
              .config("spark.sql.maxPlanStringLength", "10000").config("spark.sql.ui.retainedExecutions", "5")
              .config("spark.ui.retainedJobs", "20").config("spark.ui.retainedStages", "20").getOrCreate())
    yield sesion
    sesion.stop()


@pytest.fixture(scope="session")
def lake_original(tmp_path_factory, spark):
    """El lake generado una sola vez y las filas de cada Excel, contadas en el .xlsx: {tipo: {archivo: filas}}."""
    base = tmp_path_factory.mktemp("lake")
    origen = base / "origen"
    origen.mkdir()
    subprocess.run([sys.executable, str(RAIZ / "generador/generar.py")], cwd=origen, check=True)
    for t in TABLAS:
        spark.read.csv(str(origen / f"salida/csv/{t}.csv"), header=True, inferSchema=True) \
            .write.parquet(f"{base}/bronze/erp/{t}/fecha_carga=2026-12-24")
    spark.createDataFrame([], "seq long, tabla string, operacion string, fila_id string, datos string") \
        .write.parquet(f"{base}/bronze/cdc/fecha_carga=2026-12-24")
    filas_excel = collections.defaultdict(dict)
    for archivo in (origen / "salida/excel").glob("*.xlsx"):
        tipo = archivo.stem.split("_")[0]
        filas = [[v.date().isoformat() if isinstance(v, dt.datetime) else v for v in fila]
                 for fila in openpyxl.load_workbook(archivo, read_only=True).active.iter_rows(values_only=True)]
        filas_excel[tipo][archivo.stem] = len(filas) - 1      # sin la cabecera
        escribir_csv(base / "bronze/excel_csv" / tipo / CARGA_1 / f"{archivo.stem}.csv", filas)
    shutil.copytree(RAIZ / "config", base / "config")
    # una fila mala a proposito: debe terminar en cuarentena, no en silver. Con 9 buenas: es justo el limite de 10 %
    escribir_csv(base / "bronze/excel_csv/cosecha" / CARGA_1 / "mala.csv",
                 [CABECERA_COSECHA, ["ayer", "Cultivo Demo 1", "Freedom", "50", "-5"],
                  *[["2024-03-01", "Archivo de prueba", "Freedom", 50, 100 + n] for n in range(9)]])
    filas_excel["cosecha"]["mala"] = 10
    return spark, base, dict(filas_excel)
