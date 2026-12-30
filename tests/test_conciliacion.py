"""La cadena completa como en AWS: PostgreSQL, foto, CDC, silver y gold en Iceberg, y la conciliacion al final.
Cada error a proposito se mete en una copia y tiene que aparecer en el informe.

Construir la cadena tarda varios minutos. Con la variable CADENA=<carpeta> se guarda ahi y otra corrida la reutiliza."""
import glob
import io
import json
import os
import pathlib
import runpy
import shutil
import subprocess
import sys
import types

import pytest

from conftest import RAIZ, TABLAS

PG = sorted(glob.glob("/usr/lib/postgresql/*/bin"))
pytestmark = pytest.mark.skipif(not PG, reason="PostgreSQL esta en la imagen de pruebas (Docker)")
PUERTO = 5545


def conectar(bd):
    import psycopg2
    con = psycopg2.connect(host="/tmp", port=PUERTO, user="postgres", dbname=bd)
    con.autocommit = True
    return con


def sql(bd, *ordenes):
    con = conectar(bd)
    for orden in ordenes:
        con.cursor().execute(orden)
    con.close()


class Cadena:
    """Los jobs reales de glue/, con un Glue y un S3 de mentira y una base PostgreSQL de verdad."""
    def __init__(self, spark, lake):
        self.spark, self.lake, self.bd = spark, lake, "cadena"

    def job(self, nombre, *argumentos):
        with pytest.MonkeyPatch.context() as mp:
            glue = types.SimpleNamespace(spark_session=self.spark, extract_jdbc_conf=lambda _: {
                "fullUrl": f"jdbc:postgresql://localhost:{PUERTO}/{self.bd}", "user": "postgres", "password": "x"})
            sin_marca = type("NoSuchKey", (Exception,), {})

            def get_object(Bucket, Key):
                if not (pathlib.Path(Bucket) / Key).exists():
                    raise sin_marca
                return {"Body": io.BytesIO((pathlib.Path(Bucket) / Key).read_bytes())}

            def put_object(Bucket, Key, Body):
                (pathlib.Path(Bucket) / Key).parent.mkdir(exist_ok=True)
                (pathlib.Path(Bucket) / Key).write_bytes(Body)
            s3 = types.SimpleNamespace(get_object=get_object, put_object=put_object, exceptions=types.SimpleNamespace(NoSuchKey=sin_marca))
            for modulo, partes in {"awsglue": {}, "awsglue.context": {"GlueContext": lambda _: glue},
                                   "awsglue.utils": {"getResolvedOptions": lambda *_: {"BASE": str(self.lake), "CONEXION": "rds-floricola"}},
                                   "boto3": {"client": lambda _: s3}}.items():
                falso = types.ModuleType(modulo)
                falso.__dict__.update(partes)
                mp.setitem(sys.modules, modulo, falso)
            mp.setattr(sys, "argv", [f"{nombre}.py", "--base", str(self.lake), "--catalogo", str(self.lake / "iceberg"), *argumentos])
            runpy.run_path(str(RAIZ / f"glue/{nombre}.py"))

    def silver_y_gold(self):
        self.job("silver")
        self.job("gold", "--sql", str(RAIZ / "sql/gold"))

    def tabla(self, nombre):
        return self.spark.table(f"lake.floricola_{nombre}")

    def sin_explicar(self):
        """{(comparacion, tabla, medida): diferencia} de lo que hace fallar el job."""
        return {(r["comparacion"][0], r["tabla"], r["medida"]): float(r["diferencia"])
                for r in self.tabla("auditoria.resumen").where("explicada = 'no' and not informativa").collect()}

    def detalle(self, letra, tabla):
        return self.tabla("auditoria.detalle").where(f"comparacion like '{letra}.%' and tabla = '{tabla}' and explicada = 'no'").collect()

    def falla(self):
        with pytest.raises(RuntimeError, match="sin explicar"):
            self.job("conciliacion")
        return self.sin_explicar()


@pytest.fixture(scope="module")
def limpia(request, spark, tmp_path_factory):
    """Repite la historia de AWS: 4 cambios en el CDC, foto con marca 4 y despues 30 511 precios que viajan por el CDC."""
    carpeta = pathlib.Path(os.environ.get("CADENA") or tmp_path_factory.mktemp("cadena"))
    lake, datos_pg = carpeta / "lake", carpeta / "pg"
    como = lambda orden: subprocess.run(["su", "postgres", "-c", orden], check=True, stdout=subprocess.DEVNULL)
    arrancar = lambda: como(f"{PG[-1]}/pg_ctl -w -D {datos_pg} -o '-p {PUERTO} -k /tmp' -l /tmp/pg_cadena.log start")
    parar = lambda modo: como(f"{PG[-1]}/pg_ctl -w -D {datos_pg} -m {modo} stop")
    cadena = Cadena(spark, lake)
    if (carpeta / "copia").exists():
        arrancar()
        cadena.job("conciliacion")             # con el codigo de ahora, no con el que construyo la cadena
        yield cadena
        parar("fast")
        return
    original = request.getfixturevalue("lake_original")[1]
    shutil.copytree(original / "bronze/excel_csv", lake / "bronze/excel_csv")
    (lake / "bronze/excel_csv/cosecha/fecha_carga=2026-12-24/mala.csv").unlink()
    shutil.copytree(RAIZ / "config", lake / "config")

    datos_pg.mkdir()
    for d in [datos_pg, *datos_pg.parents][:-2]:      # postgres tiene que poder llegar a su carpeta
        d.chmod(0o755)
    shutil.chown(datos_pg, "postgres")
    como(f"{PG[-1]}/initdb -A trust -D {datos_pg}")
    arrancar()
    sql("postgres", "create database cadena")
    sql("cadena", (RAIZ / "sql/01_esquema.sql").read_text(encoding="utf-8"))
    con = conectar("cadena")
    for t in TABLAS:
        with open(original / f"origen/salida/csv/{t}.csv", encoding="utf-8") as h:
            con.cursor().copy_expert(f"copy {t} from stdin with (format csv, header true)", h)
    con.close()
    # precios de antes: distintos de los finales en todas las lineas menos 6, como en AWS
    precios = {"pedido_lineas": ["precio_tallo"], "factura_lineas": ["precio_unitario", "base"], "facturas": ["subtotal", "total"]}
    for t, cols in precios.items():
        sql("cadena", f"create table nuevo_{t} as select id, {', '.join(cols)} from {t}",
            f"update {t} set {', '.join(f'{c} = {c} + 1' for c in cols)}"
            + ("" if t == "facturas" else f" where id not in (select id from {t} order by id limit 6)"))
    sql("cadena", (RAIZ / "sql/02_cdc.sql").read_text(encoding="utf-8"),
        *[f"update facturas set estado = 'anulada' where secuencial = {n}" for n in (5130, 5131, 5133)],
        "update clientes set pais = 'Canadá' where nombre = 'Cliente Demo 36'")
    cadena.job("cdc_a_bronze")
    cadena.job("erp_a_bronze")
    for t, cols in precios.items():
        sql("cadena", f"update {t} x set {', '.join(f'{c} = n.{c}' for c in cols)} from nuevo_{t} n where n.id = x.id"
                      f" and ({', '.join('x.' + c for c in cols)}) is distinct from ({', '.join('n.' + c for c in cols)})", f"drop table nuevo_{t}")
    cadena.job("cdc_a_bronze")
    cadena.silver_y_gold()
    cadena.job("origen_a_auditoria")
    shutil.copytree(lake, carpeta / "copia")
    cadena.job("conciliacion")
    yield cadena
    parar("fast")


@pytest.fixture
def cadena(limpia):
    """La cadena limpia, con una base propia; al terminar, el lake vuelve a quedar como estaba."""
    sql("postgres", "drop database if exists danada with (force)", "create database danada template cadena")
    limpia.bd = "danada"
    yield limpia
    limpia.bd = "cadena"
    shutil.rmtree(limpia.lake)
    shutil.copytree(limpia.lake.parent / "copia", limpia.lake)


def sin_cdc(cadena, orden):
    """Un cambio en la base que el CDC no registra."""
    sql(cadena.bd, f"set session_replication_role = replica; {orden}")
    cadena.job("origen_a_auditoria")


# ---------- la corrida limpia ----------
def test_silver_y_gold_en_iceberg_dan_las_cifras_de_control(limpia):
    una = lambda consulta: tuple(limpia.spark.sql(consulta).first())
    assert una("select sum(tallos), sum(monto), count(distinct factura_id) from lake.floricola_gold.fact_ventas")[::2] == (5_804_625, 4976)
    assert float(una("select sum(monto) from lake.floricola_gold.fact_ventas")[0]) == 1_879_547.66
    assert una("select count(*), sum(tallos_totales) from lake.floricola_gold.fact_cosecha") == (6678, 6_495_164)
    assert una("select count_if(not cuadra), count(*) from lake.floricola_silver.calidad") == (0, 16)
    assert limpia.spark.read.parquet(f"{limpia.lake}/bronze/cdc").count() == 4 + 30_511


def test_la_corrida_limpia_no_deja_nada_sin_explicar(limpia):
    assert limpia.tabla("auditoria.resumen").where("explicada = 'no'").count() == 0
    assert limpia.tabla("auditoria.detalle").where("explicada = 'no'").count() == 0
    r = {(x["comparacion"][0], x["tabla"], x["medida"]): x for x in limpia.tabla("auditoria.resumen").collect()}
    assert {t for c, t, _ in r if c == "a"} == set(TABLAS)
    assert all(x["diferencia"] == 0 for (c, _, _), x in r.items() if c in "abd")       # solo c y e tienen diferencias
    assert r["b", "cambios", "filas"]["origen"] == 30_515


def test_cada_diferencia_esperada_sale_listada_con_su_motivo(limpia):
    d = limpia.tabla("auditoria.detalle").where("comparacion like 'c.%'")
    assert d.where("motivo is null").count() == 0
    faltan = {r["tabla"]: r["n"] for r in d.where("tipo = 'falta'").groupBy("tabla").agg({"*": "count"}).toDF("tabla", "n").collect()}
    assert faltan == {"clientes": 6, "variedades": 4}
    # los ID reapuntados son los que usan un registro repetido en la base: ni uno mas, ni uno menos
    con = conectar("cadena")
    cur = con.cursor()
    config = json.loads((RAIZ / "config/conciliacion.json").read_text(encoding="utf-8"))["unificados"]
    for t, columna, padre in (("facturas", "cliente_id", "clientes"), ("pedidos", "cliente_id", "clientes"),
                              ("factura_lineas", "variedad_id", "variedades"), ("pedido_lineas", "variedad_id", "variedades")):
        cur.execute(f"select id::text from {t} where {columna}::text = any(%s)", ([p["repetido"] for p in config[padre]["pares"]],))
        en_base = {x for x, in cur.fetchall()}
        assert en_base and {r["clave"] for r in d.where(f"tabla = '{t}' and columna = '{columna}'").collect()} == en_base, t
    con.close()


def test_la_copia_del_origen_no_puede_escribir_en_la_base(limpia):
    with pytest.raises(Exception, match="read-only transaction"):
        (limpia.spark.read.format("jdbc").option("url", f"jdbc:postgresql://localhost:{PUERTO}/cadena").option("user", "postgres")
         .option("driver", "org.postgresql.Driver").option("options", "-c default_transaction_read_only=on")
         .option("query", "select setval('cambios_seq_seq', 1)").load().collect())


# ---------- errores a proposito ----------
def test_falta_una_fila_en_bronze(cadena):
    sin_cdc(cadena, "insert into lotes select gen_random_uuid(), empresa_id, 'PERDIDO', recepcion_linea_id, variedad_id, largo_cm, 10, fecha_ingreso from lotes limit 1")
    s = cadena.falla()
    assert s["a", "lotes", "filas"] == -1 and s["a", "lotes", "suma de tallos_iniciales"] == -10
    assert [r["tipo"] for r in cadena.detalle("a", "lotes")] == ["falta"]
    assert {k[0] for k in s} == {"a"}


def test_sobra_una_fila_en_bronze(cadena):
    sin_cdc(cadena, "delete from recepcion_devoluciones where id = (select id from recepcion_devoluciones order by id limit 1)")
    s = cadena.falla()
    assert s["a", "recepcion_devoluciones", "filas"] == 1
    assert [r["tipo"] for r in cadena.detalle("a", "recepcion_devoluciones")] == ["sobra"]


def test_un_centavo_en_la_base(cadena):
    sin_cdc(cadena, "update factura_lineas set base = base + 0.01 where id = (select id from factura_lineas order by id limit 1)")
    s = cadena.falla()
    assert s == {("a", "factura_lineas", "filas iguales en todas las columnas"): -1, ("a", "factura_lineas", "suma de base"): -0.01}
    (d,) = cadena.detalle("a", "factura_lineas")
    assert d["columna"] == "base" and float(d["destino"]) - float(d["origen"]) == pytest.approx(-0.01)


def test_errores_en_silver_y_en_gold(cadena):
    """Una fila de menos, una de mas y un centavo, cada uno en una tabla distinta: salen todos a la vez."""
    q = cadena.spark.sql
    primera = lambda t, c="id": q(f"select min({c}) from lake.floricola_{t}").first()[0]
    q(f"delete from lake.floricola_silver.productos where id = '{primera('silver.productos')}'")
    q("insert into lake.floricola_silver.motivos_devolucion select 'inventado', empresa_id, 'De más', activo, _procesado_en from lake.floricola_silver.motivos_devolucion limit 1")
    q(f"insert into lake.floricola_silver.lotes select * from lake.floricola_silver.lotes where id = '{primera('silver.lotes')}'")
    q(f"update lake.floricola_silver.pedido_lineas set precio_tallo = precio_tallo + 0.01 where id = '{primera('silver.pedido_lineas')}'")
    q(f"delete from lake.floricola_gold.fact_cosecha where recepcion_linea_id = '{primera('gold.fact_cosecha', 'recepcion_linea_id')}'")
    q(f"update lake.floricola_gold.fact_ventas set monto = monto - 0.01 where factura_linea_id = '{primera('gold.fact_ventas', 'factura_linea_id')}'")
    q("insert into lake.floricola_gold.fact_pedidos select 'inventado', numero_pedido, cliente_id, fecha_pedido, fecha_despacho, dias_despacho, estado, _procesado_en from lake.floricola_gold.fact_pedidos limit 1")
    s = cadena.falla()
    assert s["c", "productos", "filas"] == -1
    assert s["c", "motivos_devolucion", "filas"] == 1
    assert s["c", "lotes", "claves repetidas o vacías"] == 1
    assert s["c", "pedido_lineas", "suma de precio_tallo"] == 0.01
    assert s["d", "fact_cosecha", "filas"] == -1
    assert s["d", "fact_ventas", "suma de monto"] == -0.01
    assert s["d", "fact_pedidos", "filas"] == 1
    assert {k[0] for k in s} == {"c", "d"}


def test_un_cambio_confirmado_tarde_se_detecta(cadena, capsys):
    """La deuda conocida: A toma su seq antes que B, B confirma, corre el CDC y despues confirma A. A no se carga nunca."""
    tarde = conectar(cadena.bd)
    tarde.autocommit = False
    tarde.cursor().execute("update clientes set correo = 'tarde@example.com' where nombre = 'Cliente Demo 01'")
    sql(cadena.bd, "update clientes set correo = 'a-tiempo@example.com' where nombre = 'Cliente Demo 02'")
    cadena.job("cdc_a_bronze")
    tarde.commit()
    tarde.close()
    cadena.job("cdc_a_bronze")
    assert "cambios cargados: 0" in capsys.readouterr().out         # el CDC no lo ve
    cadena.job("origen_a_auditoria")
    s = cadena.falla()
    assert s["b", "cambios", "filas"] == -1 and "1 cambios con seq menor" in capsys.readouterr().out
    assert [r["clave"] for r in cadena.detalle("b", "cambios")] == ["30516"]
    assert [(r["columna"], r["origen"]) for r in cadena.detalle("a", "clientes")] == [("correo", "tarde@example.com")]


def test_un_cambio_cargado_dos_veces_se_detecta(cadena):
    cdc = f"{cadena.lake}/bronze/cdc"
    cadena.spark.read.parquet(cdc).where("seq = 7").drop("fecha_carga").write.mode("append").parquet(f"{cdc}/fecha_carga=2026-12-31")
    s = cadena.falla()
    assert s == {("b", "cambios", "filas"): 1, ("b", "cambios", "claves repetidas o vacías"): 1}


def test_un_cliente_unificado_de_mas(cadena):
    """Dos clientes distintos quedan con el mismo ID fiscal: silver los une y nadie lo aprobo."""
    sql(cadena.bd, "update clientes set id_fiscal = 'DEMO-00001' where nombre = 'Cliente Demo 02'")
    cadena.job("cdc_a_bronze")
    cadena.silver_y_gold()
    cadena.job("origen_a_auditoria")
    s = cadena.falla()
    assert s["c", "clientes", "filas"] == -7                         # 6 previstos y 1 que no
    assert [r["tipo"] for r in cadena.detalle("c", "clientes")] == ["falta"]
    assert s["c", "facturas", "filas iguales en todas las columnas"] < 0      # sus facturas cambiaron de cliente
    assert {k[0] for k in s} == {"c"}


def test_lo_previsto_que_no_ocurrio_tambien_se_detecta(cadena):
    """Un ID que debia reapuntarse, un pais que debia corregirse y un cliente que debia unificarse, y quedaron como en el origen."""
    par = json.loads((RAIZ / "config/conciliacion.json").read_text(encoding="utf-8"))["unificados"]["clientes"]["pares"][0]
    movida = cadena.spark.read.parquet(f"{cadena.lake}/auditoria/origen/facturas").where(f"cliente_id = '{par['repetido']}'").first()["id"]
    q = cadena.spark.sql
    q(f"update lake.floricola_silver.facturas set cliente_id = '{par['repetido']}' where id = '{movida}'")
    canada = q("select min(id) from lake.floricola_silver.clientes where pais_original = 'Canada'").first()[0]
    q(f"update lake.floricola_silver.clientes set pais = 'Canada' where id = '{canada}'")
    columnas = ", ".join(c for c in cadena.tabla("silver.clientes").columns if c != "id")
    q(f"insert into lake.floricola_silver.clientes (id, {columnas}) select '{par['repetido']}', {columnas} from lake.floricola_silver.clientes where id = '{par['principal']}'")
    s = cadena.falla()
    assert s["c", "facturas", "valores previstos sin cambiar"] == 1
    assert s["c", "clientes", "valores previstos sin cambiar"] == 1
    assert s["c", "clientes", "registros previstos sin unificar"] == 1


def test_el_excel_distinto_del_erp_se_informa_pero_no_falla(cadena):
    q = cadena.spark.sql
    q("update lake.floricola_silver.excel_cosecha set finca = 'Finca inventada' where tallos = (select max(tallos) from lake.floricola_silver.excel_cosecha)")
    cadena.job("conciliacion")
    assert cadena.sin_explicar() == {}
    assert {r["tipo"] for r in cadena.detalle("e", "cosecha")} == {"falta", "sobra"}
