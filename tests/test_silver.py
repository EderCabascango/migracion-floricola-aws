"""Corre silver completo en local (Parquet en vez de Iceberg) sobre datos generados."""
import collections
import json
import pathlib
import runpy
import shutil
import sys

import pytest

from conftest import CABECERA_COSECHA, CARGA_1, CARGA_2, RAIZ, TABLAS, escribir_csv


@pytest.fixture
def lake(lake_original, tmp_path):
    """Copia propia para cada prueba: ninguna ve los archivos que agrega otra."""
    spark, base, _ = lake_original
    for carpeta in ("bronze", "config"):
        shutil.copytree(base / carpeta, tmp_path / "lake" / carpeta)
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
    otras = [["2025-03-01", "Otras entregas", "Freedom", 50, 300 + n] for n in range(8)]      # para no pasar el 10 % del archivo
    escribir_csv(pathlib.Path(base) / "bronze/excel_csv/cosecha" / CARGA_1 / "dos_entregas.csv",
                 [CABECERA_COSECHA, entrega, entrega, *otras])
    correr(monkeypatch, base, "--duplicados", "apartar")
    assert calidad(spark, base)["excel_cosecha"]["cuadra"]
    en_silver = spark.read.parquet(f"{base}/silver/excel_cosecha").where("finca = 'Dos entregas reales'")
    apartadas = spark.read.parquet(f"{base}/silver/cuarentena").where("fila like '%Dos entregas reales%'").collect()
    assert en_silver.count() == 1                          # se perdio una entrega real
    assert [r["motivo"] for r in apartadas] == ["duplicado_exacto"]


def test_cdc_solo_aplica_los_cambios_posteriores_a_la_foto(lake, monkeypatch):
    """Una foto mas nueva no debe ser pisada por un cambio anterior a ella."""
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


def cambiar_clientes(spark, base, cambios):
    """Deja en el CDC un UPDATE por cliente: {id_fiscal: {columna: valor}}. Devuelve {id_fiscal: id}."""
    filas = {r["id_fiscal"]: r for r in spark.read.parquet(f"{base}/bronze/erp/clientes").drop("fecha_carga").collect() if r["correo"]}
    spark.createDataFrame([(n, "clientes", "UPDATE", filas[f]["id"], json.dumps({**filas[f].asDict(), **nuevo}))
                           for n, (f, nuevo) in enumerate(cambios.items(), 1)],
                          "seq long, tabla string, operacion string, fila_id string, datos string") \
        .write.mode("append").parquet(f"{base}/bronze/cdc/fecha_carga=2026-12-24")
    return {f: filas[f]["id"] for f in cambios}


def test_paises_con_nombre_oficial_y_desconocido_por_revisar(lake, monkeypatch, capsys):
    spark, base = lake
    escritos = {"DEMO-00001": "Canadá", "DEMO-00002": "  cANADA ", "DEMO-00003": "PAÍSES   bajos",
                "DEMO-00005": "Canada\u0301",   # tilde como caracter aparte
                "DEMO-00006": "Atlantida", "DEMO-00012": None, "DEMO-00016": " "}
    ids = cambiar_clientes(spark, base, {f: {"pais": p} for f, p in escritos.items()})
    correr(monkeypatch, base)

    clientes = {r["id"]: r for r in spark.read.parquet(f"{base}/silver/clientes").collect()}
    pais = {f: clientes[i]["pais"] for f, i in ids.items()}
    assert pais == {"DEMO-00001": "Canadá", "DEMO-00002": "Canadá", "DEMO-00003": "Países Bajos", "DEMO-00005": "Canadá",
                    "DEMO-00006": "Por revisar", "DEMO-00012": "Por revisar", "DEMO-00016": "Por revisar"}
    assert {r["pais"] for r in clientes.values()} == {"Canadá", "España", "Estados Unidos", "Kazajistán", "Países Bajos",
                                                      "Rusia", "Por revisar"}
    assert clientes[ids["DEMO-00006"]]["pais_original"] == "Atlantida"      # se conserva lo escrito

    # el desconocido no va a cuarentena ni arrastra sus facturas, y se cuenta en un aviso
    c = calidad(spark, base)
    assert len(clientes) == 40 and all(r["cuadra"] for r in c.values())
    assert [c[t]["cuarentena"] for t in ("clientes", "facturas", "factura_lineas")] == [0, 0, 0]
    aviso = spark.read.parquet(f"{base}/silver/avisos").first()
    assert aviso["cantidad"] == 3 and "Atlantida" in aviso["detalle"] and "(vacio)" in aviso["detalle"]
    assert "AVISO: 3 clientes con pais por revisar" in capsys.readouterr().out


def test_la_lista_de_paises_sale_de_la_configuracion(lake, monkeypatch):
    spark, base = lake
    config = pathlib.Path(base) / "config/negocio.json"
    negocio = json.loads(config.read_text(encoding="utf-8"))
    negocio["paises"].remove("Rusia")
    config.write_text(json.dumps(negocio), encoding="utf-8")
    correr(monkeypatch, base)
    clientes = spark.read.parquet(f"{base}/silver/clientes")
    assert clientes.where("pais = 'Rusia'").count() == 0
    por_revisar = clientes.where("pais = 'Por revisar'")
    assert por_revisar.count() > 0 and {r["pais_original"] for r in por_revisar.collect()} == {"Rusia"}
