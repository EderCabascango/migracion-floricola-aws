"""El UPDATE de precios contra un PostgreSQL real (dentro de Docker): cambia solo precios, viaja por el CDC y se puede deshacer."""
import csv
import glob
import os
import pathlib
import subprocess
import sys
import uuid
import zipfile

import pytest

from conftest import RAIZ

sys.path.insert(0, str(RAIZ / "sql"))
import actualizar_precios  # noqa: E402
import paquete_precios  # noqa: E402

PG = sorted(glob.glob("/usr/lib/postgresql/*/bin"))
sin_postgres = pytest.mark.skipif(not PG, reason="PostgreSQL esta en la imagen de pruebas (Docker)")
i = lambda n: str(uuid.UUID(int=n))
FACTURAS = {101: (5129, "emitida"), 102: (5130, "anulada"), 103: (5131, "anulada"), 104: (5133, "anulada")}
CABECERA = {"pedido_lineas": ["precio_tallo"], "factura_lineas": ["precio_unitario", "base"], "facturas": ["subtotal", "total"]}


@pytest.fixture(scope="module")
def servidor(tmp_path_factory):
    datos = pathlib.Path("/tmp/pg_precios")
    como = lambda orden: subprocess.run(["su", "postgres", "-c", orden], check=True, stdout=subprocess.DEVNULL)
    como(f"{PG[-1]}/initdb -A trust -D {datos}")
    como(f"{PG[-1]}/pg_ctl -w -D {datos} -o '-p 5544 -k /tmp' -l /tmp/pg.log start")
    yield
    como(f"{PG[-1]}/pg_ctl -D {datos} -m immediate stop")


@pytest.fixture
def base(servidor):
    """Cuatro facturas de una linea a 0.30 (tres anuladas por el CDC) y pedido_lineas sin trigger, como esta en AWS."""
    import psycopg2
    con = psycopg2.connect(host="/tmp", port=5544, user="postgres", dbname="postgres")
    cur = con.cursor()
    cur.execute("drop schema public cascade; create schema public")
    cur.execute((RAIZ / "sql/01_esquema.sql").read_text(encoding="utf-8"))
    for f, (secuencial, estado) in FACTURAS.items():
        cur.execute("insert into facturas(id, secuencial, subtotal, iva, total, estado) values (%s,%s,30,0,30,%s)", (i(f), secuencial, estado))
        cur.execute("insert into factura_lineas(id, factura_id, cantidad, precio_unitario, base) values (%s,%s,100,0.30,30)", (i(f + 100), i(f)))
        cur.execute("insert into pedido_lineas(id, bonches, precio_tallo) values (%s,4,0.30)", (i(f + 200),))
    cur.execute((RAIZ / "sql/02_cdc.sql").read_text(encoding="utf-8"))
    cur.execute("drop trigger cdc on pedido_lineas")
    con.commit()
    yield con
    con.close()


@pytest.fixture
def precios(tmp_path):
    """Precio nuevo: 0.25. La factura 101 conserva su precio: no debe generar cambios."""
    nuevo = lambda f: ("0.30", "30.0") if f == 101 else ("0.25", "25.0")
    filas = {"pedido_lineas": [[i(f + 200), "0.3", nuevo(f)[0]] for f in FACTURAS],
             "factura_lineas": [[i(f + 100), "0.3", nuevo(f)[0], "30.0", nuevo(f)[1]] for f in FACTURAS],
             "facturas": [[i(f), "30.0", nuevo(f)[1], "30.0", nuevo(f)[1]] for f in FACTURAS]}
    for t, cols in CABECERA.items():
        with open(tmp_path / f"{t}.csv", "w", newline="", encoding="utf-8") as h:
            csv.writer(h).writerows([["id", *[f"{c}_{x}" for c in cols for x in ("anterior", "nuevo")]], *filas[t]])
    return tmp_path


def todo(con, sql):
    cur = con.cursor()
    cur.execute(sql)
    return cur.fetchall()


def foto(con):
    return [todo(con, f"select to_jsonb(x)::text from {t} x order by id") for t in CABECERA]


@sin_postgres
def test_cambia_solo_precios_y_viaja_por_el_cdc(base, precios):
    sin_precio = "select to_jsonb(x) - 'subtotal' - 'total' from facturas x order by id"
    antes = todo(base, sin_precio)
    assert actualizar_precios.actualizar(base, precios) == {"pedido_lineas": 3, "factura_lineas": 3, "facturas": 3}
    base.rollback()                                            # lo que se lee ahora es lo confirmado
    assert todo(base, "select secuencial, estado, total::float from facturas order by 1") == [
        (5129, "emitida", 30), (5130, "anulada", 25), (5131, "anulada", 25), (5133, "anulada", 25)]
    assert todo(base, sin_precio) == antes
    assert todo(base, "select tabla, operacion, count(*) from cambios group by 1, 2 order by 1") == [
        ("factura_lineas", "UPDATE", 3), ("facturas", "UPDATE", 3), ("pedido_lineas", "UPDATE", 3)]
    assert todo(base, "select distinct (datos->>'precio_tallo')::float from cambios where tabla = 'pedido_lineas'") == [(0.25,)]


@sin_postgres
def test_volver_deja_los_precios_como_estaban(base, precios):
    antes = foto(base)
    actualizar_precios.actualizar(base, precios)
    actualizar_precios.actualizar(base, precios, volver=True)
    assert foto(base) == antes
    assert todo(base, "select count(*) from cambios") == [(18,)]     # la vuelta tambien viaja por el CDC


@sin_postgres
def test_repetirlo_no_cambia_nada(base, precios):
    actualizar_precios.actualizar(base, precios)
    antes = foto(base)
    with pytest.raises(RuntimeError, match="ya estaban aplicados"):
        actualizar_precios.actualizar(base, precios)
    assert foto(base) == antes and todo(base, "select count(*) from cambios") == [(9,)]


@sin_postgres
@pytest.mark.parametrize("dano, mensaje", [
    (f"update facturas set total = 31, subtotal = 31 where id = '{i(102)}'", "no tienen el precio de partida"),
    (f"delete from pedido_lineas where id = '{i(302)}'", "no coinciden entre la base y el archivo"),
    # un trigger ajeno que toca otra columna: se detecta por la huella
    ("""create function otro() returns trigger language plpgsql as $$ begin new.cantidad := 1; return new; end $$;
        create trigger otro before update on factura_lineas for each row execute function otro()""", "cambio algo que no es precio"),
])
def test_si_algo_no_cuadra_no_cambia_nada(base, precios, dano, mensaje):
    todo_cur = base.cursor()
    todo_cur.execute(dano)
    base.commit()
    antes, cambios = foto(base), todo(base, "select count(*) from cambios")
    with pytest.raises(RuntimeError, match=mensaje):
        actualizar_precios.actualizar(base, precios)
    assert foto(base) == antes and todo(base, "select count(*) from cambios") == cambios
    assert todo(base, "select count(*) from pg_trigger where tgname = 'cdc' and tgrelid = 'pedido_lineas'::regclass") == [(0,)]


@sin_postgres
def test_factura_que_no_suma_sus_lineas_se_rechaza(base, precios):
    archivo = precios / "facturas.csv"
    archivo.write_text(archivo.read_text(encoding="utf-8").replace("25.0", "26.0"), encoding="utf-8")
    antes = foto(base)
    with pytest.raises(RuntimeError, match="3 facturas no suman"):
        actualizar_precios.actualizar(base, precios)
    assert foto(base) == antes


def test_paquete(tmp_path):
    """Lleva solo ids, precios y scripts; se niega si difiere algo mas que el precio."""
    def salida(nombre, precio, tallos="100"):
        (tmp_path / nombre / "csv").mkdir(parents=True)
        for t, cols in CABECERA.items():
            (tmp_path / nombre / "csv" / f"{t}.csv").write_text(f"id,tallos,{','.join(cols)}\na,{tallos},{','.join([precio] * len(cols))}\n", encoding="utf-8")
        return tmp_path / nombre
    antes, despues = salida("antes", "0.30"), salida("despues", "0.25")
    assert paquete_precios.armar(antes, despues, tmp_path / "p.zip") == {t: 1 for t in CABECERA}
    with zipfile.ZipFile(tmp_path / "p.zip") as z:
        assert set(z.namelist()) == {f"precios/{t}.csv" for t in CABECERA} | {"sql/actualizar_precios.py", "sql/recargar_cosecha.py"}
        assert z.read("precios/facturas.csv").decode().splitlines()[1] == "a,0.30,0.25,0.30,0.25"
    with pytest.raises(RuntimeError, match="no es precio"):
        paquete_precios.armar(antes, salida("otra", "0.25", tallos="99"), tmp_path / "q.zip")
