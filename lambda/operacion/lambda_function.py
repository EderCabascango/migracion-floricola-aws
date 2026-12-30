"""Operacion del proceso: decide cuando arranca, evita dos corridas a la vez, clasifica los fallos y avisa por correo.

Unica puerta de entrada. La llaman los CSV nuevos, los Excel rechazados, el fin de cada corrida, el barrido de cada hora,
el horario diario y el comando manual (infra/correr.sh). Tambien hace pasos cortos de la corrida (infra/proceso.asl.json).

No guarda una cola: cada vez que algo la llama, mira el estado real y decide. Por eso un aviso repetido no lanza otra
corrida y un Excel que llega a mitad de una no se pierde: al terminar, sigue siendo mas nuevo que el ultimo silver.
"""
import datetime as dt
import json
import os
import re
import time
import urllib.parse

import boto3
from botocore.exceptions import ClientError

CUBO, TEMA, MAQUINA = os.environ["CUBO"], os.environ["TEMA"], os.environ["MAQUINA"]
BASE_DATOS, JOB_SILVER = "floricola-db", "bronze-a-silver"
CONTROL = "control/orquestacion/"
TURNO = CONTROL + "turno.txt"              # nombre de la ultima corrida que tomo el turno
COPIA = "auditoria/origen/"                # lo unico que esta funcion puede borrar, ademas de sus pedidos
EXCEL_CSV, RECHAZADOS = "bronze/excel_csv/", "cuarentena/excel/"
ECUADOR = dt.timezone(dt.timedelta(hours=-5))
CONSOLA = "https://us-east-2.console.aws.amazon.com"

s3, glue, rds, sns, athena, estados = (boto3.client(s) for s in ("s3", "glue", "rds", "sns", "athena", "stepfunctions"))
ahora = lambda: dt.datetime.now(dt.timezone.utc)
codigo = lambda e: e.response["Error"]["Code"]


# ================= 1. Quien arranca y cuando =================
def leer_turno():
    try:
        r = s3.get_object(Bucket=CUBO, Key=TURNO)
    except ClientError as e:
        if codigo(e) == "NoSuchKey":
            return None
        raise
    return {"corrida": r["Body"].read().decode(), "etag": r["ETag"], "desde": r["LastModified"]}


def estado_de(corrida):
    """Estado de una corrida en Step Functions, o None si nunca arranco."""
    try:
        arn = MAQUINA.replace(":stateMachine:", ":execution:") + ":" + corrida
        return estados.describe_execution(executionArn=arn)["status"]
    except ClientError as e:
        if codigo(e) != "ExecutionDoesNotExist":
            raise
        return None


def en_curso(turno):
    estado = estado_de(turno["corrida"])
    if estado is None:
        return (ahora() - turno["desde"]).total_seconds() < 60      # acaba de tomar el turno y aun no figura
    return estado == "RUNNING"


def tomar_turno(corrida, turno):
    """Escritura condicional de S3: si dos llamadas compiten, solo una gana."""
    condicion = {"IfMatch": turno["etag"]} if turno else {"IfNoneMatch": "*"}
    try:
        s3.put_object(Bucket=CUBO, Key=TURNO, Body=corrida.encode(), **condicion)
        return True
    except ClientError as e:
        if codigo(e) in ("PreconditionFailed", "ConditionalRequestConflict"):
            return False
        raise


def listar(prefijo):
    return [o for p in s3.get_paginator("list_objects_v2").paginate(Bucket=CUBO, Prefix=prefijo) for o in p.get("Contents", [])]


def excel_sin_procesar(turno):
    """Hay un CSV mas nuevo que el ultimo arranque de silver. Silver siempre lee todos los CSV."""
    nuevos = [o["LastModified"] for o in listar(EXCEL_CSV) if o["Key"].endswith(".csv")]
    if not nuevos:
        return False
    corridas = [r["StartedOn"] for r in glue.get_job_runs(JobName=JOB_SILVER, MaxResults=50)["JobRuns"]]
    if corridas and max(nuevos) <= max(corridas):
        return False
    # Si una corrida de Excel ya lo intento y fallo antes de silver, no se insiste: ya se aviso (>=: S3 guarda segundos enteros).
    # Tener el turno no basta: si AWS rechazo el arranque, la corrida no existe, nadie lo intento y hay que arrancarla
    intentado = turno and turno["corrida"].startswith("excel-") and turno["desde"] >= max(nuevos)
    return not (intentado and estado_de(turno["corrida"]))


def base_encendida():
    (base,) = rds.describe_db_instances(DBInstanceIdentifier=BASE_DATOS)["DBInstances"]
    return base["DBInstanceStatus"] not in ("stopped", "stopping")


def decidir(terminada=None, barrido=False):
    """Arranca lo que haga falta, si no hay otra corrida. Devuelve una frase para quien pregunto."""
    turno = leer_turno()
    if turno and turno["corrida"] != terminada and en_curso(turno):
        return f"Hay una corrida en curso: {turno['corrida']}."
    pedidos = {o["Key"].removeprefix(CONTROL + "pedido_") for o in listar(CONTROL + "pedido_")}
    if "base" in pedidos:
        origen = "base"
    elif barrido and base_encendida():
        origen = "apagar"
    elif "excel" in pedidos or excel_sin_procesar(turno):
        origen = "excel"
    else:
        return "No hay nada pendiente."
    corrida = f"{origen}-{ahora():%Y%m%d-%H%M%S}"
    if not tomar_turno(corrida, turno):
        return "Otra corrida acaba de tomar el turno."
    estados.start_execution(stateMachineArn=MAQUINA, name=corrida, input=json.dumps({"origen": origen}))
    # la corrida de la base tambien procesa los Excel
    for p in pedidos & {"base": {"base", "excel"}, "excel": {"excel"}, "apagar": set()}[origen]:
        s3.delete_object(Bucket=CUBO, Key=CONTROL + "pedido_" + p)
    return f"Arrancó la corrida {corrida}."


def arrancar(origen):
    """Pedido manual o del horario. Se anota antes de decidir: si hay otra corrida, arranca cuando esa termine."""
    if origen not in ("base", "excel"):
        raise ValueError("origen debe ser base o excel")
    s3.put_object(Bucket=CUBO, Key=f"{CONTROL}pedido_{origen}", Body=b"")
    respuesta = decidir()
    return respuesta + (" El pedido queda anotado y arranca cuando termine." if not respuesta.startswith("Arrancó") else "")


# ================= 2. Fallos: temporales o de datos =================
# El mensaje original nunca va en el correo: puede traer valores de una fila. Solo se usa para elegir la frase.
LIMITE = ("Hay demasiadas filas en cuarentena: una tabla o un archivo Excel supera el límite de config/negocio.json. "
          "Silver quedó como estaba y gold no arrancó. El log dice cuál.")
DEFINITIVOS = [
    (r"Cuarentena sobre el limite", LIMITE),
    (r"Llego sin filas", "Una tabla o un archivo Excel llegó sin filas. Silver quedó como estaba y gold no arrancó. El log dice cuál."),
    (r"No cuadra", "Silver no cuadra: las filas leídas no coinciden con válidas + cuarentena + unificadas."),
    (r"Gold no se escribio", "Gold encontró datos que no cumplen sus controles y no escribió nada. Sigue la versión anterior."),
    (r"diferencias? sin explicar", "La conciliación encontró diferencias sin explicar entre el origen y el destino."),
    (r"bronze no tiene las mismas columnas", "Una tabla de la base cambió de columnas y bronze no las tiene."),
    (r"La lista de paises|Limite de cuarentena|San Valentin:|mes-dia", "Hay un error en config/negocio.json."),
    (r"no es de solo lectura", "La sesión con la base no quedó en solo lectura."),
    (r"AccessDenied|not authorized|LAUNCH ERROR.*download", "Falta un permiso de AWS o un archivo del job."),
]
TEMPORALES = [
    # silver lee los Excel dos veces y compara: si entra un archivo entre las dos lecturas, repetir lo arregla
    (r"entraron \d+ filas y los archivos vigentes tienen", "Silver leyó un número de filas distinto al de los archivos Excel."),
    (r"ConcurrentRunsExceeded", "Glue todavía no había liberado el job."),
    (r"InvalidD[Bb]InstanceState", "La base no estaba en un estado que permitiera la operación."),
    (r"BaseNoEnciende", "La base no quedó disponible en 20 minutos."),
    (r"Connection (refused|reset|timed out)|connection attempt failed|Communications link|starting up|SocketTimeout",
     "No hubo conexión con la base."),
    (r"Throttl|Rate exceeded|SlowDown|ServiceUnavailable|Service Unavailable|InternalServiceException|InternalServerError"
     r"|InternalFailure|Internal service error|LimitExceeded|InsufficientCapacity|TooManyRequests", "AWS no pudo atender el pedido en ese momento."),
    (r"ExecutorLostFailure|executor.*lost|heartbeat timed out|OutOfMemory|out of memory|Container killed", "Glue perdió una máquina o se quedó sin memoria."),
]
TIEMPO = "El paso superó su tiempo máximo."
DESCONOCIDO = "Fallo no reconocido. Hay que leer el log antes de repetir."
NOMBRES = {"encender-base": "encender la base", "revisar-silver": "revisar la cuarentena y los países",
           "borrar-copia": "borrar la copia del origen", "avisar-apagado": "avisar que se apagó la base"}


def hora(cuando=None):
    return f"{(cuando or ahora()).astimezone(ECUADOR):%d/%m/%Y %H:%M} (hora de Ecuador)"


def clasificar(paso, error, corrida, reintentados):
    tipo, causa = str(error.get("Error", "")), str(error.get("Cause", ""))
    try:
        job = json.loads(causa)
        job = job if isinstance(job, dict) else {}
    except ValueError:
        job = {}
    mensaje = f"{tipo} {job.get('ErrorMessage') or causa}"
    buscar = lambda reglas: next((texto for patron, texto in reglas if re.search(patron, mensaje, re.S)), None)
    definitivo = buscar(DEFINITIVOS)
    temporal = None if definitivo else buscar(TEMPORALES)
    if not (definitivo or temporal) and (tipo == "States.Timeout" or job.get("JobRunState") == "TIMEOUT"):
        definitivo = TIEMPO
    reintentar = bool(temporal) and paso not in reintentados
    motivo = definitivo or temporal or DESCONOCIDO
    if temporal and not reintentar:
        motivo += " Se reintentó una vez y volvió a fallar."
    if definitivo == LIMITE:
        motivo += detalle_cuarentena()
    if job.get("Id"):
        log = (f"{CONSOLA}/gluestudio/home?region=us-east-2#/job/{paso}/run/{job['Id']}\n"
               f"o CloudWatch, grupo /aws-glue/jobs/error, registro {job['Id']}")
    else:
        log = f"Step Functions, proceso floricola-proceso, corrida {corrida}"
    return {"paso": paso, "reintentar": reintentar, "reintentados": reintentados + [paso] * reintentar,
            "texto": f"Paso que falló: {NOMBRES.get(paso, paso)}\nMotivo: {motivo}\nHora: {hora()}\nCorrida: {corrida}\nLog: {log}\n\n"
                     "Los pasos siguientes no corrieron."}


def contar_datos_por_revisar():
    """([(tabla, motivo, filas en cuarentena)], clientes con pais por revisar). Solo cuenta: nunca lee el contenido de las filas."""
    consulta = ("select tabla, motivo, count(*) from floricola_silver.cuarentena group by 1, 2 union all "
                "select '', '', coalesce(sum(cantidad), 0) from floricola_silver.avisos where aviso = 'clientes_con_pais_por_revisar' "
                "order by 1, 2")
    i = athena.start_query_execution(QueryString=consulta, WorkGroup="primary",
                                     ResultConfiguration={"OutputLocation": f"s3://{CUBO}/athena/"})["QueryExecutionId"]
    for _ in range(45):
        estado = athena.get_query_execution(QueryExecutionId=i)["QueryExecution"]["Status"]["State"]
        if estado not in ("QUEUED", "RUNNING"):
            break
        time.sleep(2)
    if estado != "SUCCEEDED":
        raise RuntimeError(f"Athena termino en {estado}")
    filas = [[c.get("VarCharValue", "") for c in f["Data"]] for f in athena.get_query_results(QueryExecutionId=i)["ResultSet"]["Rows"][1:]]
    return [(t, m, int(n)) for t, m, n in filas if t], sum(int(n) for t, _, n in filas if not t)


def por_tabla_y_motivo(cuarentena, maximo=30):
    lineas = [f"  - {t}: {n} por {m}" for t, m, n in cuarentena]
    return "\n".join(lineas[:maximo] + [f"  - y {len(lineas) - maximo} motivos más"] * (len(lineas) > maximo))


def detalle_cuarentena():
    """Para el correo del limite. Si no se puede contar, el correo sale igual."""
    try:
        return "\nFilas en cuarentena, por tabla y motivo:\n" + por_tabla_y_motivo(contar_datos_por_revisar()[0])
    except Exception as e:
        print(f"No se pudo contar la cuarentena: {type(e).__name__}")
        return "\nEl detalle está en Athena: floricola_silver.cuarentena"


# ================= 3. Correos =================
def avisar(asunto, texto):
    sns.publish(TopicArn=TEMA, Subject=f"Floricola: {asunto}"[:99], Message=texto)      # SNS solo admite ASCII en el asunto


def corrida_terminada(detalle):
    """Fin de una corrida: si no termino bien, avisa; y arranca lo que haya quedado pendiente."""
    estado, corrida = detalle["status"], detalle["name"]
    if estado == "FAILED" and "Paso que falló" in (detalle.get("cause") or ""):
        avisar(f"fallo en {detalle.get('error')}", detalle["cause"])
    elif estado != "SUCCEEDED":
        motivo = {"ABORTED": "Alguien la detuvo a mano.", "TIMED_OUT": "Superó su tiempo máximo de 4 horas."}.get(estado, DESCONOCIDO)
        avisar("la corrida no termino", f"Paso que falló: la corrida completa\nMotivo: {motivo}\nHora: {hora()}\nCorrida: {corrida}\n"
               f"Log: Step Functions, proceso floricola-proceso, corrida {corrida}\n\n"
               "La base pudo quedar encendida. Si es así, el barrido de cada hora la apaga y avisa.")
    return decidir(terminada=corrida)


def archivos(registros):
    claves = [urllib.parse.unquote_plus(r["s3"]["object"]["key"]) for r in registros]
    for clave in claves:
        if clave.startswith(RECHAZADOS):
            tipo = clave.split("/")[2]
            tipo = tipo if tipo in ("cosecha", "mermas", "precios") else "tipo desconocido"
            avisar("Excel rechazado", f"Paso que falló: convertir el Excel de {tipo}\n"      # sin el nombre: podria traer datos
                   f"Motivo: el archivo está dañado o no tiene las columnas esperadas.\nHora: {hora()}\n"
                   f"Dónde está: s3://{CUBO}/{RECHAZADOS}, carpeta de {tipo}\nLog: CloudWatch, grupo /aws/lambda/excel-a-csv\n\n"
                   "Ese archivo no entró a silver. Corrígelo y súbelo otra vez.")
    if any(c.startswith(EXCEL_CSV) and c.endswith(".csv") for c in claves):
        return decidir()
    return "Sin CSV nuevos."


# ================= 4. Pasos cortos de la corrida =================
def comprobar_turno(corrida):
    turno = leer_turno()
    if not turno or turno["corrida"] != corrida:
        raise RuntimeError("Esta corrida no tiene el turno. Se arranca con infra/correr.sh")
    return "ok"


def revisar_silver(corrida):
    """Avisa si silver aparto filas o si hay paises por revisar. Solo cuenta: el correo no lleva datos."""
    cuarentena, sin_pais = contar_datos_por_revisar()
    total = sum(n for _, _, n in cuarentena)
    lineas = []
    if total:
        lineas.append(f"- {total} filas en cuarentena, dentro del límite. Se ven en Athena: floricola_silver.cuarentena\n{por_tabla_y_motivo(cuarentena)}")
    if sin_pais:
        lineas.append(f"- {sin_pais} clientes con país por revisar. Se ven en Athena: floricola_silver.avisos")
    if lineas:
        avisar("datos por revisar", "Silver terminó, pero hay datos por revisar:\n" + "\n".join(lineas) +
               f"\n\nHora: {hora()}\nCorrida: {corrida}\nLog: CloudWatch, grupo /aws-glue/jobs/output, job {JOB_SILVER}\n\nEl proceso sigue.")
    return {"cuarentena": total, "sin_pais": sin_pais}


def borrar_copia():
    """Borra auditoria/origen/ y nada mas. La politica del rol tampoco permite otra ruta."""
    claves = [o["Key"] for o in listar(COPIA)]
    for n in range(0, len(claves), 1000):
        r = s3.delete_objects(Bucket=CUBO, Delete={"Objects": [{"Key": c} for c in claves[n:n + 1000]], "Quiet": True})
        if r.get("Errors"):
            raise RuntimeError(f"No se borraron {len(r['Errors'])} archivos: {r['Errors'][0].get('Code')}")
    return {"borrados": len(claves)}


def avisar_apagado(corrida):
    avisar("la base estaba encendida y se apago", "La base floricola-db estaba encendida sin ninguna corrida. Ya está apagada.\n"
           "Motivo probable: AWS la enciende sola a los 7 días de estar apagada, o alguien la encendió a mano.\n"
           f"Hora: {hora()}\nCorrida: {corrida}\nLog: RDS, base floricola-db, pestaña de registros y eventos")
    return "ok"


ACCIONES = {
    "arrancar": lambda e: arrancar(e["origen"]),
    "barrido": lambda e: decidir(barrido=True),
    "turno": lambda e: comprobar_turno(e["corrida"]),
    "clasificar": lambda e: clasificar(e["paso"], e["error"], e["corrida"], e["reintentados"]),
    "revisar-silver": lambda e: revisar_silver(e["corrida"]),
    "borrar-copia": lambda e: borrar_copia(),
    "avisar-apagado": lambda e: avisar_apagado(e["corrida"]),
}


def lambda_handler(event, context):
    if "Records" in event:
        respuesta = archivos(event["Records"])
    elif event.get("source") == "aws.states":
        respuesta = corrida_terminada(event["detail"])
    else:
        respuesta = ACCIONES[event["accion"]](event)
    print(respuesta if isinstance(respuesta, str) else json.dumps(respuesta, ensure_ascii=False))
    return respuesta
