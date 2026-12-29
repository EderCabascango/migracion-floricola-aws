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


def consultar(consulta):
    return (spark.read.format("jdbc").option("url", jdbc["fullUrl"]).option("user", jdbc["user"])
            .option("password", jdbc["password"]).option("driver", "org.postgresql.Driver")
            .option("query", consulta).load())


# Marca: el ultimo seq del CDC, leido ANTES que las tablas. Silver aplica despues solo los cambios
# con seq mayor, porque los anteriores ya estan dentro de la foto.
marca = consultar("select coalesce(max(seq), 0) as seq from cambios").first()[0]
spark.createDataFrame([(int(marca),)], "seq_desde long") \
    .write.mode("overwrite").parquet(f"{args['BASE']}/bronze/erp/_marca/fecha_carga={fecha}")
print("marca cdc", marca)

for tabla in TABLAS:
    df = consultar(f"select * from {tabla}")
    df.write.mode("overwrite").parquet(f"{args['BASE']}/bronze/erp/{tabla}/fecha_carga={fecha}")
    print(tabla, df.count())
