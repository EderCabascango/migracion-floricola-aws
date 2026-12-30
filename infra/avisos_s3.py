"""Agrega o quita los avisos de la fase 4 en el bucket, sin perder los que ya existen.

put-bucket-notification-configuration reemplaza TODO: por eso se lee lo actual, se cambia solo lo nuestro, se escribe y se
vuelve a leer. Si lo leido no es lo esperado, se restaura lo anterior y se avisa.
Uso: python infra/avisos_s3.py poner <arn de la funcion> | quitar     (bucket en la variable BUCKET)
"""
import json
import os
import pathlib
import subprocess
import sys

NUESTROS = {"floricola-excel-csv": ("bronze/excel_csv/", ".csv"), "floricola-excel-rechazado": ("cuarentena/excel/", "")}
LISTA = "LambdaFunctionConfigurations"


def quitar(actual):
    """La misma configuracion sin los avisos nuestros."""
    nueva = {k: v for k, v in actual.items() if k != "ResponseMetadata"}
    resto = [a for a in nueva.pop(LISTA, []) if a.get("Id") not in NUESTROS]
    return {**nueva, LISTA: resto} if resto else nueva


def poner(actual, funcion):
    """La configuracion actual, intacta, mas los avisos nuestros. Repetirlo da lo mismo."""
    nueva = quitar(actual)
    avisos = [{"Id": i, "LambdaFunctionArn": funcion, "Events": ["s3:ObjectCreated:*"],
               "Filter": {"Key": {"FilterRules": [{"Name": "Prefix", "Value": p}] + ([{"Name": "Suffix", "Value": s}] if s else [])}}}
              for i, (p, s) in NUESTROS.items()]
    return {**nueva, LISTA: nueva.get(LISTA, []) + avisos}


def normal(c):
    """Para comparar sin que importen el orden de los avisos ni mayusculas en Prefix/Suffix."""
    return {k: sorted((json.dumps(a, sort_keys=True).lower() for a in v)) if isinstance(v, list) else v for k, v in c.items()}


def aws(*args):
    r = subprocess.run(["aws", "s3api", *args, "--bucket", os.environ["BUCKET"]], capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(r.stderr.strip())
    return r.stdout


def leer():
    return json.loads(aws("get-bucket-notification-configuration") or "{}")


def escribir(configuracion):
    aws("put-bucket-notification-configuration", "--notification-configuration", json.dumps(configuracion))


def main(accion, funcion=None):
    antes = leer()
    respaldo = pathlib.Path("salida/avisos-s3-anteriores.json")      # carpeta fuera del repositorio
    respaldo.parent.mkdir(exist_ok=True)
    respaldo.write_text(json.dumps(antes, indent=2), encoding="utf-8")
    nueva = poner(antes, funcion) if accion == "poner" else quitar(antes)
    if normal(nueva) == normal(antes):
        print("avisos del bucket: ya estaban bien, no se cambio nada")
        return
    escribir(nueva)
    if normal(leer()) != normal(nueva):
        escribir(antes)
        raise SystemExit("Los avisos del bucket no quedaron como se esperaba: se restauro la configuracion anterior")
    ajenos = len(quitar(nueva).get(LISTA, []))
    print(f"avisos del bucket: {accion} listo; se conservan {ajenos} que ya existian. Respaldo en {respaldo}")


if __name__ == "__main__":
    main(*sys.argv[1:])
