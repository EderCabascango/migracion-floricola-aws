"""La carga completa guarda la marca del CDC antes de copiar las tablas.
Corre glue/erp_a_bronze.py con un Glue y una base de origen simulados (sin AWS)."""
import datetime as dt
import pathlib
import runpy
import subprocess
import sys
import types

import pytest

RAIZ = pathlib.Path(__file__).parents[1]
TABLAS = ["variedades", "productos", "clientes", "motivos_devolucion", "cultivos", "recepciones",
          "recepcion_lineas", "lotes", "recepcion_devoluciones", "pedidos", "pedido_lineas",
          "facturas", "factura_lineas"]
MARCA_SIMULADA = 777


class Lector:
    """Reemplaza spark.read.format('jdbc'): cada consulta devuelve datos locales o la marca."""

    def __init__(self, simulador):
        self.simulador, self.consulta = simulador, None

    def format(self, _):
        return self

    def option(self, clave, valor):
        if clave == "query":
            self.consulta = valor
        return self

    def load(self):
        self.simulador.consultas.append(self.consulta)
        return self.simulador.responder(self.consulta)


class EspacioSimulado:
    """Envuelve la sesion real de Spark y cambia solo la lectura desde la base de origen."""

    def __init__(self, spark, salida):
        self._spark, self._salida, self.consultas = spark, salida, []

    @property
    def read(self):
        return Lector(self)

    def responder(self, consulta):
        if "max(seq)" in consulta:
            return self._spark.createDataFrame([(MARCA_SIMULADA,)], "seq long")
        tabla = consulta.removeprefix("select * from ").strip()
        return self._spark.read.csv(str(self._salida / f"csv/{tabla}.csv"), header=True, inferSchema=True)

    def __getattr__(self, nombre):
        return getattr(self._spark, nombre)


@pytest.fixture(scope="module")
def salida(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("origen")
    subprocess.run([sys.executable, str(RAIZ / "generador/generar.py")], cwd=carpeta, check=True,
                   stdout=subprocess.DEVNULL)
    return carpeta / "salida"


def test_guarda_la_marca_antes_que_las_tablas(spark, salida, tmp_path, monkeypatch):
    espacio = EspacioSimulado(spark, salida)
    glue = types.SimpleNamespace(
        spark_session=espacio,
        extract_jdbc_conf=lambda _: {"fullUrl": "jdbc:postgresql://simulada", "user": "u", "password": "p"})
    awsglue = types.ModuleType("awsglue")
    contexto = types.ModuleType("awsglue.context")
    contexto.GlueContext = lambda _sc: glue
    utilidades = types.ModuleType("awsglue.utils")
    utilidades.getResolvedOptions = lambda argv, nombres: {"BASE": str(tmp_path), "CONEXION": "rds-floricola"}
    monkeypatch.setitem(sys.modules, "awsglue", awsglue)
    monkeypatch.setitem(sys.modules, "awsglue.context", contexto)
    monkeypatch.setitem(sys.modules, "awsglue.utils", utilidades)

    runpy.run_path(str(RAIZ / "glue/erp_a_bronze.py"))

    hoy = dt.date.today().isoformat()
    assert "max(seq)" in espacio.consultas[0]                     # la marca va primero
    assert [c for c in espacio.consultas[1:]] == [f"select * from {t}" for t in TABLAS]
    marca = spark.read.parquet(f"{tmp_path}/bronze/erp/_marca/fecha_carga={hoy}").first()["seq_desde"]
    assert marca == MARCA_SIMULADA
    for t in TABLAS:
        assert (tmp_path / f"bronze/erp/{t}/fecha_carga={hoy}").is_dir(), t
