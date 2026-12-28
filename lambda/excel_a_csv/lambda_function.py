import csv, io, datetime, urllib.parse
import boto3
import openpyxl

s3 = boto3.client("s3")

ESPERADAS = {
    "cosecha": ["Fecha", "Finca", "Variedad", "Largo", "Tallos"],
    "mermas":  ["Fecha", "Finca", "Variedad", "Tallos", "Motivo"],
    "precios": ["Variedad", "Largo", "Precio por tallo", "Vigente desde"],
}

def texto(valor):
    if isinstance(valor, datetime.datetime):
        return valor.date().isoformat()
    return "" if valor is None else valor

def lambda_handler(event, context):
    for r in event["Records"]:
        bucket = r["s3"]["bucket"]["name"]
        clave = urllib.parse.unquote_plus(r["s3"]["object"]["key"])
        tipo = clave.split("/")[2]                      # cosecha, mermas o precios

        cuerpo = s3.get_object(Bucket=bucket, Key=clave)["Body"].read()
        try:
            hoja = openpyxl.load_workbook(io.BytesIO(cuerpo), read_only=True).active
            filas = hoja.iter_rows(values_only=True)
            cabecera = list(next(filas))
            if cabecera != ESPERADAS.get(tipo):
                raise ValueError(f"columnas inesperadas: {cabecera}")
        except Exception as error:
            # Archivo danado o con otro formato: se aparta, no se pierde
            s3.put_object(Bucket=bucket, Key=clave.replace("bronze/", "cuarentena/", 1), Body=cuerpo)
            print(f"RECHAZADO {clave}: {error}")
            continue

        salida = io.StringIO()
        escritor = csv.writer(salida)
        escritor.writerow(cabecera)
        n = 0
        for fila in filas:
            escritor.writerow([texto(v) for v in fila])
            n += 1
        destino = clave.replace("bronze/excel/", "bronze/excel_csv/", 1).rsplit(".", 1)[0] + ".csv"
        s3.put_object(Bucket=bucket, Key=destino, Body=salida.getvalue().encode("utf-8"))
        print(f"OK {clave} -> {destino} ({n} filas)")
