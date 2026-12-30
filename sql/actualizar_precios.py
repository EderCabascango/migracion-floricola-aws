"""Cambia SOLO los precios de pedidos y facturas con UPDATE, en una unica transaccion. Los cambios viajan por el CDC.

Uso: python sql/actualizar_precios.py [--perfil floricola] [--volver]
Lee precios/<tabla>.csv (id, precio anterior y nuevo), que arma sql/paquete_precios.py.
Antes de cambiar nada exige que la base tenga exactamente los precios de partida. --volver hace el camino inverso.
Pide la clave con entrada oculta; no la muestra ni la guarda. Si algo no cuadra, no cambia nada.
"""
import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from recargar_cosecha import RAIZ, conectar  # noqa: E402

PRECIOS = {"pedido_lineas": ["precio_tallo"], "factura_lineas": ["precio_unitario", "base"], "facturas": ["subtotal", "total"]}
INTACTAS = ["variedades", "productos", "clientes", "motivos_devolucion", "cultivos", "recepciones", "recepcion_lineas",
            "lotes", "recepcion_devoluciones", "pedidos"]
ANULADAS_POR_CDC = (5130, 5131, 5133)


def actualizar(con, carpeta, volver=False):
    """Confirma solo si todo cuadra; si no, deshace y lanza el error. Devuelve {tabla: filas cambiadas}."""
    desde, hacia = ("nuevo", "anterior") if volver else ("anterior", "nuevo")
    cur = con.cursor()

    def uno(consulta):
        cur.execute(consulta)
        return cur.fetchone()[0]

    def huella(t):
        """Contenido de la tabla sin sus columnas de precio."""
        return uno(f"select md5(string_agg((to_jsonb(x) - array{PRECIOS[t]})::text, '|' order by id)) from {t} x")

    def distintas(t, lado):
        """Filas cuyo precio en la base no es el del archivo (anterior o nuevo)."""
        cols = PRECIOS[t]
        return uno(f"select count(*) from {t} x join precios_{t} p on p.id = x.id where ({', '.join('x.' + c for c in cols)})"
                   f" is distinct from ({', '.join(f'p.{c}_{lado}' for c in cols)})")

    def estado_anuladas():
        cur.execute("select secuencial, estado from facturas where secuencial in %s order by 1", (ANULADAS_POR_CDC,))
        return cur.fetchall()

    try:
        cur.execute("set local lock_timeout = '10s'")
        cur.execute(f"lock table {', '.join(PRECIOS)}, cambios in share row exclusive mode")
        # pedido_lineas no tenia trigger: sin el, sus cambios no llegarian al CDC
        for t in PRECIOS:
            if not uno(f"select count(*) from pg_trigger where tgname = 'cdc' and tgrelid = '{t}'::regclass and tgenabled <> 'D'"):
                cur.execute(f"create trigger cdc after insert or update or delete on {t} "
                            "for each row execute function registrar_cambio()")
                print(f"{t}: se agrego el trigger del CDC")

        for t, cols in PRECIOS.items():
            pares = [f"{c}_{lado}" for c in cols for lado in ("anterior", "nuevo")]
            cur.execute(f"create temp table precios_{t} (id uuid primary key, {', '.join(p + ' numeric(14,4) not null' for p in pares)}) on commit drop")
            with open(carpeta / f"{t}.csv", encoding="utf-8", newline="") as h:
                cur.copy_expert(f"copy precios_{t} (id, {', '.join(pares)}) from stdin with (format csv, header true)", h)
            sin_par = uno(f"select count(*) from {t} x full join precios_{t} p on p.id = x.id where x.id is null or p.id is null")
            if sin_par or not uno(f"select count(*) from {t}"):
                raise RuntimeError(f"{t}: {sin_par} filas no coinciden entre la base y el archivo")
        if not any(distintas(t, hacia) for t in PRECIOS):
            raise RuntimeError("estos precios ya estaban aplicados")
        for t in PRECIOS:
            n = distintas(t, desde)
            if n:
                raise RuntimeError(f"{t}: {n} filas no tienen el precio de partida esperado")

        antes = {t: uno(f"select count(*) from {t}") for t in INTACTAS}
        huellas, anuladas = {t: huella(t) for t in PRECIOS}, estado_anuladas()
        ultimo = uno("select coalesce(max(seq), 0) from cambios")

        cambiadas = {}
        for t, cols in PRECIOS.items():
            esperadas = distintas(t, hacia)
            cur.execute(f"update {t} x set {', '.join(f'{c} = p.{c}_{hacia}' for c in cols)} from precios_{t} p where p.id = x.id"
                        f" and ({', '.join('x.' + c for c in cols)}) is distinct from ({', '.join(f'p.{c}_{hacia}' for c in cols)})")
            cambiadas[t] = cur.rowcount
            print(f"{t}: {cur.rowcount} filas con precio nuevo")
            if cur.rowcount != esperadas or distintas(t, hacia):
                raise RuntimeError(f"{t}: se cambiaron {cur.rowcount} filas de {esperadas}")

        errores = [f"{t}: cambio algo que no es precio" for t in PRECIOS if huella(t) != huellas[t]]
        errores += [f"{t}: cambio su numero de filas" for t in INTACTAS if uno(f"select count(*) from {t}") != antes[t]]
        if estado_anuladas() != anuladas:
            errores.append("cambio el estado de las facturas anuladas")
        n = uno("select count(*) from facturas f left join (select factura_id, sum(base) as suma from factura_lineas group by 1) l"
                " on l.factura_id = f.id where abs(f.total - coalesce(l.suma, 0)) > 0.02 or f.subtotal <> f.total")
        if n:
            errores.append(f"{n} facturas no suman lo mismo que sus lineas")
        cur.execute("select tabla, count(*) from cambios where seq > %s and operacion = 'UPDATE' group by tabla", (ultimo,))
        registrados = dict(cur.fetchall())
        if registrados != {t: c for t, c in cambiadas.items() if c}:
            errores.append(f"el CDC registro {registrados}")
        if errores:
            raise RuntimeError("; ".join(errores))
        final = uno("select max(seq) from cambios")
        con.commit()
    except BaseException:
        con.rollback()
        raise
    print("Facturas anuladas por el CDC:", ", ".join(f"{s} {e}" for s, e in anuladas))
    print(f"CONFIRMADO. {sum(cambiadas.values())} cambios en el CDC: seq de {ultimo} a {final}. Solo cambiaron los precios.")
    return cambiadas


def main():
    opciones = argparse.ArgumentParser()
    opciones.add_argument("--perfil", help="perfil del CLI; en CloudShell no hace falta")
    opciones.add_argument("--volver", action="store_true", help="regresa a los precios anteriores")
    o = opciones.parse_args()
    con = conectar(o.perfil)
    try:
        actualizar(con, RAIZ / "precios", o.volver)
    finally:
        con.close()


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        sys.exit(f"NO SE CAMBIO NADA: {type(error).__name__}: {error}")
