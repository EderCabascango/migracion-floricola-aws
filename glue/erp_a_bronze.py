"""Carga completa: copia cada tabla de la base de origen a bronze, sin corregir nada."""
import datetime as dt
import sys

from awsglue.context import GlueContext
from awsglue.utils import getResolvedOptions
from pyspark.context import SparkContext

TABLAS = ["variedades", "productos", "clientes", "motivos_devolucion", "cultivos", "recepciones",
          "recepcion_lineas", "lotes", "recepcion_devoluciones", "pedidos", "pedido_lineas",
          "facturas", "factura_lineas"]

args = getResolvedOptions(sys.argv, ["BASE", "CONEXION"])
glue = GlueContext(SparkContext.getOrCreate())
spark = glue.spark_session
jdbc = glue.extract_jdbc_conf(args["CONEXION"])      # la clave no esta en el codigo
fecha = dt.date.today().isoformat()

for tabla in TABLAS:
    df = (spark.read.format("jdbc").option("url", jdbc["fullUrl"]).option("user", jdbc["user"])
          .option("password", jdbc["password"]).option("driver", "org.postgresql.Driver")
          .option("query", f"select * from {tabla}").load())
    df.write.mode("overwrite").parquet(f"{args['BASE']}/bronze/erp/{tabla}/fecha_carga={fecha}")
    print(tabla, df.count())
