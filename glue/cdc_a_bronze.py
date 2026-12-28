"""CDC: lleva a bronze solo los cambios posteriores a la ultima marca guardada."""
import datetime as dt
import sys

import boto3
from awsglue.context import GlueContext
from awsglue.utils import getResolvedOptions
from pyspark.context import SparkContext
from pyspark.sql import functions as F

args = getResolvedOptions(sys.argv, ["BASE", "CONEXION"])
glue = GlueContext(SparkContext.getOrCreate())
spark = glue.spark_session
jdbc = glue.extract_jdbc_conf(args["CONEXION"])

s3 = boto3.client("s3")
bucket = args["BASE"].removeprefix("s3://")
try:
    ultimo = int(s3.get_object(Bucket=bucket, Key="control/cdc_ultimo.txt")["Body"].read())
except s3.exceptions.NoSuchKey:
    ultimo = 0

consulta = ("select seq, tabla, operacion, fila_id::text as fila_id, datos::text as datos, cambiado_en "
            f"from cambios where seq > {ultimo}")
df = (spark.read.format("jdbc").option("url", jdbc["fullUrl"]).option("user", jdbc["user"])
      .option("password", jdbc["password"]).option("driver", "org.postgresql.Driver")
      .option("query", consulta).load()).cache()

n = df.count()
if n:
    df.write.mode("append").parquet(f"{args['BASE']}/bronze/cdc/fecha_carga={dt.date.today().isoformat()}")
    nuevo = df.agg(F.max("seq")).first()[0]
    # la marca avanza solo despues de escribir: si el job falla, los cambios se vuelven a leer
    s3.put_object(Bucket=bucket, Key="control/cdc_ultimo.txt", Body=str(nuevo).encode())
print(f"cambios cargados: {n}")
