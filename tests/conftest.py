"""Una sola sesion de Spark para todas las pruebas."""
import pytest
from pyspark.sql import SparkSession


@pytest.fixture(scope="session")
def spark():
    # Spark guarda en memoria el texto del plan de cada consulta. Los de silver son enormes y, al sumarse
    # varias corridas en la misma sesion, agotaban la memoria: se acorta el texto y se guardan pocos.
    sesion = (SparkSession.builder.master("local[2]").config("spark.driver.memory", "2g")
              .config("spark.ui.enabled", "false").config("spark.sql.shuffle.partitions", "4")
              .config("spark.sql.maxPlanStringLength", "10000").config("spark.sql.ui.retainedExecutions", "5")
              .config("spark.ui.retainedJobs", "20").config("spark.ui.retainedStages", "20").getOrCreate())
    yield sesion
    sesion.stop()
