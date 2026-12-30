"""silver -> gold: dimensiones, hechos, resumen de clientes y proyeccion de San Valentin.

Cada tabla es un archivo SQL (sql/gold/<tabla>.sql) que lee vistas silver_<tabla> y las tablas gold anteriores.
Primero se calcula y se comprueba todo; solo si todo esta bien se escribe.
Argumentos: --base <ruta del lake>   --config <negocio.json>   --sql <carpeta de los .sql>
"""
import json
import re
import sys
from decimal import Decimal
from pyspark.sql import SparkSession, functions as F

def argumento(nombre, por_defecto):
    return sys.argv[sys.argv.index(nombre) + 1] if nombre in sys.argv else por_defecto

BASE = argumento("--base", "s3://fuyu-floricola-lake-wladi")
RUTA_CONFIG = argumento("--config", f"{BASE}/config/negocio.json")
RUTA_SQL = argumento("--sql", f"{BASE}/scripts/gold")
CATALOGO_LOCAL = argumento("--catalogo", "")   # solo en pruebas: carpeta de un catalogo Iceberg local
ICEBERG = BASE.startswith("s3://") or bool(CATALOGO_LOCAL)

b = SparkSession.builder
if CATALOGO_LOCAL:
    b = (b.config("spark.sql.catalog.lake", "org.apache.iceberg.spark.SparkCatalog")
          .config("spark.sql.catalog.lake.type", "hadoop").config("spark.sql.catalog.lake.warehouse", CATALOGO_LOCAL))
elif ICEBERG:
    b = (b.config("spark.sql.extensions", "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
          .config("spark.sql.catalog.lake", "org.apache.iceberg.spark.SparkCatalog")
          .config("spark.sql.catalog.lake.catalog-impl", "org.apache.iceberg.aws.glue.GlueCatalog")
          .config("spark.sql.catalog.lake.io-impl", "org.apache.iceberg.aws.s3.S3FileIO")
          .config("spark.sql.catalog.lake.warehouse", f"{BASE}/gold/"))
spark = b.getOrCreate()
spark.catalog.clearCache()

def texto(ruta):
    return spark.read.text(ruta, wholetext=True).first()[0]

def con_valores(consulta):
    """Pone cada :parametro como valor dentro del SQL. No se usa spark.sql(args=...): en Glue 6.0 (Spark 4.1) la extension de
    Iceberg descarta esos parametros. Un nombre desconocido falla (KeyError)."""
    return re.sub(r":([a-z_]+)", lambda m: LITERALES[m[1]], consulta)

def escribir(df, nombre):
    if ICEBERG:
        df.writeTo(f"lake.floricola_gold.{nombre}").using("iceberg").createOrReplace()
    else:
        df.write.mode("overwrite").parquet(f"{BASE}/gold/{nombre}")

# ================= 1. Reglas de negocio y tablas de silver =================
negocio = json.loads(texto(RUTA_CONFIG), parse_float=Decimal)
PARAMETROS = {
    "sv_inicio": negocio["san_valentin"]["inicio"], "sv_fin": negocio["san_valentin"]["fin"],
    "meses": negocio["clientes"]["meses"],
    "umbral_baja": negocio["clientes"]["umbral_baja"], "umbral_sube": negocio["clientes"]["umbral_sube"],
}
if PARAMETROS["sv_inicio"] > PARAMETROS["sv_fin"]:
    raise RuntimeError("San Valentin: la fecha de inicio es posterior a la de fin")
for p in ("sv_inicio", "sv_fin"):
    if not re.fullmatch(r"\d\d-\d\d", PARAMETROS[p]):
        raise RuntimeError(f"{p}: se esperaba mes-dia (MM-DD) y llego {PARAMETROS[p]!r}")
LITERALES = {p: f"'{v}'" if isinstance(v, str) else str(v) for p, v in PARAMETROS.items()}

# El Excel no esta en esta lista a proposito: la cosecha oficial es la del ERP
silver = {}
for t in ("variedades", "clientes", "cultivos", "motivos_devolucion", "facturas", "factura_lineas",
          "recepciones", "recepcion_lineas", "recepcion_devoluciones", "pedidos"):
    silver[t] = spark.table(f"lake.floricola_silver.{t}") if ICEBERG else spark.read.parquet(f"{BASE}/silver/{t}")
    silver[t].createOrReplaceTempView(f"silver_{t}")

# ================= 2. Calcular cada tabla con su SQL =================
CLAVES = {   # tabla: clave que no se puede repetir. El orden importa: cada SQL usa las tablas de arriba
    "dim_fecha": "fecha", "dim_variedad": "variedad_id", "dim_cliente": "cliente_id",
    "dim_finca": "finca_id", "dim_motivo": "motivo_id",
    "fact_ventas": "factura_linea_id", "fact_anuladas": "factura_linea_id",
    "fact_cosecha": "recepcion_linea_id", "fact_rechazo": "devolucion_id",
    "fact_pedidos": "pedido_id",
    "resumen_clientes": "cliente_id", "proy_san_valentin": "variedad_id",
}
gold = {}
for t in CLAVES:
    gold[t] = spark.sql(con_valores(texto(f"{RUTA_SQL}/{t}.sql"))).cache()
    gold[t].createOrReplaceTempView(t)

# ================= 3. Comprobar antes de escribir =================
fallos = []

# a) claves repetidas o vacias
for t, clave in CLAVES.items():
    repetidas = gold[t].groupBy(clave).count().where(F.col("count") > 1).count()
    vacias = gold[t].where(F.col(clave).isNull()).count()
    if repetidas or vacias:
        fallos.append(f"{t}: {repetidas} claves repetidas y {vacias} vacias")

# b) todo hecho tiene su dimension
DIMENSIONES = {"fecha": "dim_fecha", "fecha_pedido": "dim_fecha", "fecha_despacho": "dim_fecha", "variedad_id": "dim_variedad", "cliente_id": "dim_cliente",
               "finca_id": "dim_finca", "motivo_id": "dim_motivo"}
for t in ("fact_ventas", "fact_anuladas", "fact_cosecha", "fact_rechazo", "fact_pedidos",
          "resumen_clientes", "proy_san_valentin"):
    for col, dim in DIMENSIONES.items():
        if col in gold[t].columns:
            huerfanas = gold[t].join(gold[dim].select(F.col(CLAVES[dim]).alias(col)), col, "left_anti").count()
            if huerfanas:
                fallos.append(f"{t}: {huerfanas} filas sin {dim}")

# c) totales de gold contra silver, calculados aparte (sin usar los SQL)
def totales(df, *columnas):
    """(filas, suma de cada columna)"""
    sumas = [F.coalesce(F.sum(F.col(c).cast("decimal(14,4)")), F.lit(0)).alias(f"s{i}") for i, c in enumerate(columnas)]
    return tuple(df.agg(F.count(F.lit(1)), *sumas).first())

def lineas_de(estado):
    ids = silver["facturas"].where(F.col("estado") == estado).select(F.col("id").alias("factura_id"))
    return silver["factura_lineas"].join(ids, "factura_id", "left_semi")

def facturas_de(estado):
    return silver["facturas"].where(F.col("estado") == estado).count()

anuladas_r = silver["recepciones"].where("estado = 'anulada'").select(F.col("id").alias("recepcion_id"))
cosechadas = silver["recepcion_lineas"].join(anuladas_r, "recepcion_id", "left_anti")
descartadas = silver["recepcion_lineas"].join(anuladas_r, "recepcion_id", "left_semi").select(F.col("id").alias("linea_id"))
devueltas = silver["recepcion_devoluciones"].join(descartadas, "linea_id", "left_anti")
despachados = silver["pedidos"].where("estado <> 'anulado'").withColumn("dias", F.datediff("fecha_despacho", "fecha_pedido"))
ventas, anuladas = gold["fact_ventas"], gold["fact_anuladas"]
en_silver, en_gold = totales(silver["factura_lineas"], "cantidad", "base"), totales(ventas.unionByName(anuladas), "tallos", "monto")
CONTROL = [   # (que se compara, silver, gold)
    ("ventas: lineas, tallos, monto", totales(lineas_de("emitida"), "cantidad", "base"), totales(ventas, "tallos", "monto")),
    ("anuladas: lineas, tallos, monto", totales(lineas_de("anulada"), "cantidad", "base"), totales(anuladas, "tallos", "monto")),
    ("ventas + anuladas = todas las lineas", en_silver, en_gold),
    ("facturas emitidas", facturas_de("emitida"), ventas.select("factura_id").distinct().count()),
    ("facturas anuladas", facturas_de("anulada"), anuladas.select("factura_id").distinct().count()),
    ("cosecha: lineas, totales, exportables, rechazados",
     totales(cosechadas, "tallos_totales", "tallos_exportacion", "tallos_nacional"),
     totales(gold["fact_cosecha"], "tallos_totales", "tallos_exportables", "tallos_rechazados")),
    ("rechazo: devoluciones, tallos", totales(devueltas, "tallos"), totales(gold["fact_rechazo"], "tallos")),
    ("pedidos", silver["pedidos"].count(), gold["fact_pedidos"].count()),
    ("pedidos anulados", silver["pedidos"].where("estado = 'anulado'").count(), gold["fact_pedidos"].where("dias_despacho is null").count()),
    ("pedidos despachados, dias", totales(despachados, "dias"), totales(gold["fact_pedidos"].where("estado <> 'anulado'"), "dias_despacho")),
    ("clientes", silver["clientes"].count(), gold["dim_cliente"].count()),
    ("clientes en el resumen", silver["clientes"].count(), gold["resumen_clientes"].count()),
    ("variedades", silver["variedades"].count(), gold["dim_variedad"].count()),
    ("variedades en la proyeccion", silver["variedades"].count(), gold["proy_san_valentin"].count()),
    ("fincas", silver["cultivos"].count(), gold["dim_finca"].count()),
    ("motivos", silver["motivos_devolucion"].count(), gold["dim_motivo"].count()),
]
mostrar = lambda v: " | ".join(f"{x:,.2f}".removesuffix(".00") for x in (v if isinstance(v, tuple) else (v,)))
for que, s, g in CONTROL:
    print(f"{'OK   ' if s == g else 'FALLA'} {que}: silver {mostrar(s)} / gold {mostrar(g)}")
    if s != g:
        fallos.append(f"no coincide con silver: {que}")

# d) ninguna variedad vende mas de lo que cosecha (exportable)
vendido = ventas.groupBy("variedad_id").agg(F.sum("tallos").alias("vendido"))
exportable = gold["fact_cosecha"].groupBy("variedad_id").agg(F.sum("tallos_exportables").alias("exportable"))
for r in vendido.join(exportable, "variedad_id", "left").fillna(0, ["exportable"]).where("vendido > exportable").collect():
    fallos.append(f"variedad {r['variedad_id']} vende {r['vendido']} tallos y cosecha {r['exportable']}")

if fallos:
    raise RuntimeError("Gold no se escribio: " + "; ".join(fallos))

# ================= 4. Escribir =================
if ICEBERG:
    spark.sql("create database if not exists lake.floricola_gold")
for t, df in gold.items():
    escribir(df.withColumn("_procesado_en", F.current_timestamp()), t)
    print(f"{t}: {df.count()} filas")
