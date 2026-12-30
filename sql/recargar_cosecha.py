"""Recarga en la base de origen SOLO las cuatro tablas de cosecha, en una unica transaccion.

Uso: python sql/recargar_cosecha.py [--perfil floricola]
Lee salida/csv, lo que escribe generador/generar.py. Sin --perfil usa la sesion de AWS activa (CloudShell).
Pide la clave con entrada oculta; no la muestra ni la guarda. Si algo no cuadra, no cambia nada.
"""
import argparse
import csv
import getpass
import pathlib
import subprocess
import sys

RAIZ = pathlib.Path(__file__).resolve().parent.parent
TABLAS = ["recepciones", "recepcion_lineas", "lotes", "recepcion_devoluciones"]   # primero los padres
INTACTAS = ["variedades", "productos", "clientes", "motivos_devolucion", "cultivos",
            "pedidos", "pedido_lineas", "facturas", "factura_lineas", "cambios"]
PADRES = [("recepciones", "cultivo_id", "cultivos"), ("recepcion_lineas", "recepcion_id", "recepciones"),
          ("recepcion_lineas", "variedad_id", "variedades"), ("lotes", "recepcion_linea_id", "recepcion_lineas"),
          ("lotes", "variedad_id", "variedades"), ("recepcion_devoluciones", "linea_id", "recepcion_lineas"),
          ("recepcion_devoluciones", "motivo_id", "motivos_devolucion")]


def leer(carpeta, tabla):
    with open(carpeta / f"{tabla}.csv", encoding="utf-8", newline="") as h:
        filas = csv.reader(h)
        return next(filas), sum(1 for _ in filas)


def recargar(con, carpeta):
    """Borra y carga las cuatro tablas. Confirma solo si todo cuadra; si no, deshace y lanza el error."""
    archivos = {t: leer(carpeta, t) for t in TABLAS}
    cur = con.cursor()

    def uno(consulta):
        cur.execute(consulta)
        return cur.fetchone()[0]

    try:
        cur.execute("set local lock_timeout = '10s'")
        antes = {t: uno(f"select count(*) from {t}") for t in INTACTAS}
        for t in reversed(TABLAS):
            cur.execute(f"delete from {t}")
            print(f"{t}: {cur.rowcount} filas anteriores")
        for t in TABLAS:
            with open(carpeta / f"{t}.csv", encoding="utf-8", newline="") as h:
                cur.copy_expert(f"copy {t} ({', '.join(archivos[t][0])}) from stdin with (format csv, header true)", h)

        errores = []
        for t in TABLAS:
            n, esperadas = uno(f"select count(*) from {t}"), archivos[t][1]
            print(f"{t}: {n} filas nuevas, {esperadas} en el archivo")
            if n != esperadas or not n:
                errores.append(f"{t}: {n} de {esperadas}")
        for hija, col, padre in PADRES:
            n = uno(f"select count(*) from {hija} h left join {padre} p on p.id = h.{col} where p.id is null")
            if n:
                errores.append(f"{hija}.{col}: {n} filas sin {padre}")
        for t in INTACTAS:
            n = uno(f"select count(*) from {t}")
            if n != antes[t]:
                errores.append(f"{t} cambio de {antes[t]} a {n}")
        if errores:
            raise RuntimeError("; ".join(errores))
        con.commit()
    except BaseException:
        con.rollback()
        raise
    print("CONFIRMADO. Las demas tablas y 'cambios' conservan sus conteos:", antes)


def comando_servidor(perfil=None):
    return ["aws", "rds", "describe-db-instances", "--db-instance-identifier", "floricola-db", "--query",
            "DBInstances[0].Endpoint.Address", "--output", "text", "--region", "us-east-2",
            *(["--profile", perfil] if perfil else [])]


def conectar(perfil=None):
    """Conexion cifrada a floricola-db. Pide la clave sin mostrarla."""
    import psycopg2   # aqui, para que las pruebas no lo necesiten

    servidor = subprocess.run(comando_servidor(perfil), capture_output=True, text=True, check=True).stdout.strip()
    con = psycopg2.connect(host=servidor, dbname="floricola", user="postgres", sslmode="require", connect_timeout=15,
                           password=getpass.getpass("Clave de floricola-db (no se vera al escribir): "))
    if not con.info.ssl_in_use:
        con.close()
        raise RuntimeError("la conexion no usa SSL")
    print("Conexion cifrada:", con.info.ssl_attribute("protocol"))
    return con


def main():
    opciones = argparse.ArgumentParser()
    opciones.add_argument("--perfil", help="perfil del CLI; en CloudShell no hace falta")
    con = conectar(opciones.parse_args().perfil)
    try:
        recargar(con, RAIZ / "salida" / "csv")
    finally:
        con.close()


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as error:
        sys.exit(f"NO SE CAMBIO NADA: {type(error).__name__}: {error}")
