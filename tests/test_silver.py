"""Corre silver completo en local (Parquet en vez de Iceberg) sobre datos generados."""
import collections
import csv
import datetime as dt
import pathlib
import runpy
import shutil
import subprocess
import sys

import openpyxl
import pytest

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


@pytest.fixture(scope="module")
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
    # una fila mala a proposito: debe terminar en cuarentena, no en silver
    escribir_csv(base / "bronze/excel_csv/cosecha" / CARGA_1 / "mala.csv",
                 [CABECERA_COSECHA, ["ayer", "Cultivo Demo 1", "Freedom", "50", "-5"]])
    filas_excel["cosecha"]["mala"] = 1
    return spark, base, dict(filas_excel)


@pytest.fixture
def lake(lake_original, tmp_path):
    """Copia propia para cada prueba: ninguna ve los archivos que agrega otra."""
    spark, base, _ = lake_original
    shutil.copytree(base / "bronze", tmp_path / "lake/bronze")
    return spark, str(tmp_path / "lake")


@pytest.fixture
def filas_excel(lake_original):
    return lake_original[2]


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
    """Documenta por que no es la regla por defecto. El generador ya no produce entregas reales identicas,
    asi que se agregan aqui: misma finca, dia, variedad, largo y tallos, dos veces."""
    spark, base = lake
    entrega = ["2025-03-01", "Dos entregas reales", "Freedom", 50, 200]
    escribir_csv(pathlib.Path(base) / "bronze/excel_csv/cosecha" / CARGA_1 / "dos_entregas.csv",
                 [CABECERA_COSECHA, entrega, entrega])
    correr(monkeypatch, base, "--duplicados", "apartar")
    assert calidad(spark, base)["excel_cosecha"]["cuadra"]
    en_silver = spark.read.parquet(f"{base}/silver/excel_cosecha").where("finca = 'Dos entregas reales'")
    apartadas = spark.read.parquet(f"{base}/silver/cuarentena").where("fila like '%Dos entregas reales%'").collect()
    assert en_silver.count() == 1                          # se perdio una entrega real
    assert [r["motivo"] for r in apartadas] == ["duplicado_exacto"]


def test_cdc_solo_aplica_los_cambios_posteriores_a_la_foto(lake, monkeypatch):
    """Una foto mas nueva no debe ser pisada por un cambio anterior a ella."""
    import json
    spark, base = lake
    origen = pathlib.Path(base) / "bronze/erp"
    nueva = "fecha_carga=2026-12-25"
    for t in TABLAS:
        shutil.copytree(origen / t / "fecha_carga=2026-12-24", origen / t / nueva)
    clientes = spark.read.parquet(str(origen / "clientes" / nueva))
    filas = clientes.collect()
    conteo = collections.Counter(r["id_fiscal"] for r in filas)
    x, y = [r for r in filas if conteo[r["id_fiscal"]] == 1][:2]
    datos = lambda r, nombre: json.dumps({**r.asDict(), "nombre": nombre})
    columnas = clientes.schema.names
    cambiadas = [tuple("FOTO NUEVA" if (c == "nombre" and r["id"] == x["id"]) else r[c] for c in columnas) for r in filas]
    shutil.rmtree(origen / "clientes" / nueva)
    spark.createDataFrame(cambiadas, clientes.schema).write.parquet(str(origen / "clientes" / nueva))
    spark.createDataFrame([(100,)], "seq_desde long").write.parquet(f"{base}/bronze/erp/_marca/{nueva}")
    spark.createDataFrame([
        (50, "clientes", "UPDATE", x["id"], datos(x, "VIEJO"), ),                 # antes de la foto: no se aplica
        (150, "clientes", "UPDATE", y["id"], datos(y, "CAMBIO POSTERIOR"), ),     # despues: se aplica
    ], "seq long, tabla string, operacion string, fila_id string, datos string") \
        .write.parquet(f"{base}/bronze/cdc/{nueva}")

    correr(monkeypatch, base)

    nombres = {r["id"]: r["nombre"] for r in spark.read.parquet(f"{base}/silver/clientes").collect()}
    assert nombres[x["id"]] == "FOTO NUEVA"
    assert nombres[y["id"]] == "CAMBIO POSTERIOR"
    assert all(r["cuadra"] for r in calidad(spark, base).values())


def comprobar_excel(spark, base, esperadas):
    """Leidas y filas en silver + cuarentena, contra las filas contadas en los archivos."""
    c = calidad(spark, base)
    assert {t: c[f"excel_{t}"]["leidas"] for t in esperadas} == esperadas
    for tipo, n in esperadas.items():
        en_silver = spark.read.parquet(f"{base}/silver/excel_{tipo}").count()
        assert en_silver + c[f"excel_{tipo}"]["cuarentena"] == n, tipo


def test_excel_entran_todas_las_filas_de_los_archivos(lake, filas_excel, monkeypatch):
    spark, base = lake
    correr(monkeypatch, base)
    comprobar_excel(spark, base, {t: sum(f.values()) for t, f in filas_excel.items()})


def test_excel_cargado_dos_veces_no_se_duplica(lake, filas_excel, monkeypatch):
    spark, base = lake
    for tipo in filas_excel:
        origen = pathlib.Path(base) / "bronze/excel_csv" / tipo
        shutil.copytree(origen / CARGA_1, origen / CARGA_2)
    correr(monkeypatch, base)
    comprobar_excel(spark, base, {t: sum(f.values()) for t, f in filas_excel.items()})


def test_excel_segunda_carga_distinta_reemplaza_a_la_primera(lake, filas_excel, monkeypatch):
    spark, base = lake
    nuevas = [["2025-03-01", "Carga nueva", "Freedom", 50, 100 + n] for n in range(6)]
    nuevas.append(nuevas[0])                               # dos filas identicas: tambien se conservan
    escribir_csv(pathlib.Path(base) / "bronze/excel_csv/cosecha" / CARGA_2 / "cosecha_2025.csv", [CABECERA_COSECHA, *nuevas])
    correr(monkeypatch, base)
    esperadas = {t: sum(f.values()) for t, f in filas_excel.items()}
    esperadas["cosecha"] += len(nuevas) - filas_excel["cosecha"]["cosecha_2025"]
    comprobar_excel(spark, base, esperadas)
    de_2025 = spark.read.parquet(f"{base}/silver/excel_cosecha").where("year(fecha) = 2025").collect()
    assert sorted((r["finca"], r["tallos"]) for r in de_2025) == sorted((f[1], f[4]) for f in nuevas)


def test_excel_el_job_falla_si_no_entran_las_filas_esperadas(lake, monkeypatch):
    """Dos cargas sin fecha del mismo archivo: no se sabe cual vale. El control lo detecta y no se escribe nada."""
    _, base = lake
    for carpeta in ("a", "b"):
        escribir_csv(pathlib.Path(base) / "bronze/excel_csv/cosecha" / carpeta / "suelto.csv",
                     [CABECERA_COSECHA, ["2025-03-01", "Cultivo Demo 1", "Freedom", 50, 100],
                      ["2025-03-02", "Cultivo Demo 1", "Freedom", 50, 100]])
    with pytest.raises(RuntimeError, match="excel_cosecha"):
        correr(monkeypatch, base)
    assert not (pathlib.Path(base) / "silver").exists()
