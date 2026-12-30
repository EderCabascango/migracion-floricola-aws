"""Conciliacion, paso 1: copia la base de origen a auditoria/origen, sin corregir nada.

Va aparte de la comparacion para que la base este encendida lo minimo, y porque un job conectado a la red de la base
puede no tener salida al catalogo de Glue, que la comparacion si necesita. La sesion con la base es de solo lectura.
"""
import sys

from awsglue.context import GlueContext
from awsglue.utils import getResolvedOptions
from pyspark.context import SparkContext
from pyspark.sql import functions as F

TABLAS = ["variedades", "productos", "clientes", "motivos_devolucion", "cultivos", "recepciones",
          "recepcion_lineas", "lotes", "recepcion_devoluciones", "pedidos", "pedido_lineas",
          "facturas", "factura_lineas"]

args = getResolvedOptions(sys.argv, ["BASE", "CONEXION"])
glue = GlueContext(SparkContext.getOrCreate())
spark = glue.spark_session
jdbc = glue.extract_jdbc_conf(args["CONEXION"])      # la clave no esta en el codigo


def consultar(consulta):
    return (spark.read.format("jdbc").option("url", jdbc["fullUrl"]).option("user", jdbc["user"])
            .option("password", jdbc["password"]).option("driver", "org.postgresql.Driver")
            .option("options", "-c default_transaction_read_only=on")     # PostgreSQL rechaza cualquier escritura
            .option("query", consulta).load())


if consultar("select current_setting('transaction_read_only') as v").first()[0] != "on":
    raise RuntimeError("La sesion con la base no es de solo lectura")

CONSULTAS = {t: f"select * from {t}" for t in TABLAS}
CONSULTAS["cambios"] = "select seq, tabla, operacion, fila_id::text as fila_id, datos::text as datos from cambios"
for tabla, consulta in CONSULTAS.items():
    destino = f"{args['BASE']}/auditoria/origen/{tabla}"
    consultar(consulta).withColumn("_leido_en", F.current_timestamp()).write.mode("overwrite").parquet(destino)
    print(tabla, spark.read.parquet(destino).count())
