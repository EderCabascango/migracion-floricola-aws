"""Limite de filas en cuarentena: cuando silver sigue, cuando se detiene y que al detenerse no cambia nada."""
import json
import pathlib

import pytest
from pyspark.sql import functions as F

from conftest import CABECERA_COSECHA, CARGA_1, CARGA_2, escribir_csv
from test_silver import calidad, cambiar_clientes, correr, lake  # noqa: F401  (lake es una fixture)


def excel_con(base, malas, total, nombre="prueba"):
    """Un Excel de cosecha con esas filas malas: la fecha no se puede leer."""
    escribir_csv(pathlib.Path(base) / "bronze/excel_csv/cosecha" / CARGA_1 / f"{nombre}.csv",
                 [CABECERA_COSECHA, *[["ayer" if n < malas else "2024-03-01", "Archivo del limite", "Freedom", 50, 100 + n] for n in range(total)]])


def huella(base):
    """Todos los archivos de silver, menos cuarentena y calidad."""
    silver = pathlib.Path(base) / "silver"
    return {str(p.relative_to(silver)): p.stat().st_mtime_ns for p in silver.rglob("*")
            if p.is_file() and p.relative_to(silver).parts[0] not in ("cuarentena", "calidad")}


@pytest.mark.parametrize("malas, sigue", [(1, True), (2, True), (3, False)])      # 5 %, justo 10 % y 15 % de 20 filas
def test_limite_de_cuarentena_por_archivo(lake, monkeypatch, malas, sigue):
    spark, base = lake
    excel_con(base, malas, 20)
    if sigue:
        correr(monkeypatch, base)
        buenas = spark.read.parquet(f"{base}/silver/excel_cosecha").where("finca = 'Archivo del limite'")
        assert buenas.count() == 20 - malas
    else:
        with pytest.raises(RuntimeError, match=r"Cuarentena sobre el limite de 10 %: excel_cosecha/prueba\.csv: 3 de 20 filas \(15\.0 %\)$"):
            correr(monkeypatch, base)
        assert sorted(p.name for p in (pathlib.Path(base) / "silver").iterdir()) == ["calidad", "cuarentena"]
    # las malas quedan a la vista en los dos casos; la otra es la de mala.csv
    assert calidad(spark, base)["excel_cosecha"]["cuarentena"] == malas + 1


def test_al_detenerse_silver_queda_como_estaba(lake, monkeypatch):
    """Un archivo de 1 fila, danado, entre miles buenas: detiene el proceso. Despues, un cliente repetido en la foto hace que no cuadre."""
    spark, base = lake
    correr(monkeypatch, base)
    antes = huella(base)
    assert any(a.startswith("excel_cosecha") for a in antes) and any(a.startswith("mapa_clientes") for a in antes)

    excel_con(base, 1, 1, "pequeno")
    with pytest.raises(RuntimeError, match=r"sobre el limite de 10 %: excel_cosecha/pequeno\.csv: 1 de 1 filas"):
        correr(monkeypatch, base)
    assert huella(base) == antes
    c = calidad(spark, base)["excel_cosecha"]
    assert c["cuarentena"] == 2 and c["cuarentena"] / c["leidas"] < 0.01             # sobre el total no se habria notado
    assert spark.read.parquet(f"{base}/silver/cuarentena").where("tabla = 'excel_cosecha'").count() == 2

    (pathlib.Path(base) / "bronze/excel_csv/cosecha" / CARGA_1 / "pequeno.csv").unlink()
    foto = f"{base}/bronze/erp/clientes/fecha_carga=2026-12-24"
    clientes = spark.read.parquet(foto)
    con_facturas = spark.read.parquet(f"{base}/silver/facturas").first()["cliente_id"]
    repetido = spark.createDataFrame(clientes.where(clientes["id"] == con_facturas).collect(), clientes.schema)
    repetido.write.mode("append").parquet(foto)
    with pytest.raises(RuntimeError, match="No cuadra"):
        correr(monkeypatch, base)
    assert huella(base) == antes


def test_limite_de_cuarentena_en_una_tabla_de_la_base(lake, monkeypatch):
    spark, base = lake
    cambiar_clientes(spark, base, {f"DEMO-{n:05}": {"nombre": None} for n in (1, 2, 3, 5, 6, 12)})      # 6 de 46
    with pytest.raises(RuntimeError, match=r"sobre el limite de 10 %: .*clientes: 6 de 46 filas \(13\.0 %\)"):
        correr(monkeypatch, base)
    assert not (pathlib.Path(base) / "silver/clientes").exists()


@pytest.mark.parametrize("limite, sigue", [(0.15, True), (10, False)])
def test_el_limite_sale_de_la_configuracion(lake, monkeypatch, limite, sigue):
    _, base = lake
    excel_con(base, 3, 20)
    config = pathlib.Path(base) / "config/negocio.json"
    config.write_text(json.dumps({**json.loads(config.read_text(encoding="utf-8")), "cuarentena": {"limite": limite}}), encoding="utf-8")
    if sigue:
        correr(monkeypatch, base)
    else:                                                  # escribir 10 en vez de 0.10 apagaria el control sin avisar
        with pytest.raises(RuntimeError, match="Limite de cuarentena"):
            correr(monkeypatch, base)


@pytest.mark.parametrize("caso", ["excel nuevo", "carga nueva", "tabla"])
def test_algo_sin_filas_detiene_el_proceso(lake, monkeypatch, caso):
    spark, base = lake
    cosecha = pathlib.Path(base) / "bronze/excel_csv/cosecha"
    if caso == "excel nuevo":
        escribir_csv(cosecha / CARGA_1 / "archivo vacio.csv", [CABECERA_COSECHA])
        esperado = "excel_cosecha/archivo vacio.csv"
    elif caso == "carga nueva":                            # reemplazaria a un archivo que si tiene filas
        escribir_csv(cosecha / CARGA_2 / "cosecha_2025.csv", [CABECERA_COSECHA])
        esperado = "excel_cosecha/cosecha_2025.csv"
    else:
        ids = [r["id"] for r in spark.read.parquet(f"{base}/bronze/erp/motivos_devolucion").select("id").collect()]
        spark.createDataFrame([(n, "motivos_devolucion", "DELETE", i, "{}") for n, i in enumerate(ids, 1)],
                              "seq long, tabla string, operacion string, fila_id string, datos string") \
            .write.mode("append").parquet(f"{base}/bronze/cdc/fecha_carga=2026-12-24")
        esperado = "motivos_devolucion"
    with pytest.raises(RuntimeError, match=f"Llego sin filas: .'{esperado}'"):
        correr(monkeypatch, base)
    assert not (pathlib.Path(base) / "silver").exists()


# Filas y suma de huellas de cada tabla, sacadas con el silver.py anterior al limite (50c32d5) sobre los datos generados.
# Si cambia una regla de negocio o el generador, estos numeros cambian: hay que explicarlo antes de actualizarlos.
RESULTADOS = {
    "avisos": (1, -2169905665653947022),
    "calidad": (16, 12507845822388935856),
    "clientes": (40, 2073473889911778316),
    "cuarentena": (0, None),
    "cultivos": (4, 3267780606977677921),
    "excel_cosecha": (6806, -9578320887079582298),
    "excel_mermas": (6796, -22070526943909483683),
    "excel_precios": (72, 4243519151747388333),
    "factura_lineas": (12695, 128182429612832681861),
    "facturas": (5133, -28329159503498646019),
    "lotes": (6678, 795001482300110017956),
    "mapa_clientes": (6, 7025246626104763265),
    "mapa_variedades": (4, -5953669889200733916),
    "motivos_devolucion": (5, -4132571406791340167),
    "pedido_lineas": (12695, -479865667120042373913),
    "pedidos": (5133, -419269949308365528500),
    "productos": (24, -9181110081591556091),
    "recepcion_devoluciones": (6667, -210421179786551428956),
    "recepcion_lineas": (6678, 37205299878506299478),
    "recepciones": (1866, -189248444903390823293),
    "variedades": (6, 5861338576691068629),
}


def test_con_los_datos_actuales_los_resultados_son_identicos(lake, monkeypatch):
    spark, base = lake
    (pathlib.Path(base) / "bronze/excel_csv/cosecha" / CARGA_1 / "mala.csv").unlink()
    correr(monkeypatch, base)
    assert sorted(p.name for p in (pathlib.Path(base) / "silver").iterdir()) == sorted(RESULTADOS)
    for tabla, esperado in RESULTADOS.items():
        df = spark.read.parquet(f"{base}/silver/{tabla}").drop("_procesado_en")
        r = df.agg(F.count(F.lit(1)), F.sum(F.xxhash64(*df.columns).cast("decimal(38,0)"))).first()
        assert (r[0], r[1] and int(r[1])) == esperado, tabla
