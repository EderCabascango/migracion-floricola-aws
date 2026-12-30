"""Un AWS de mentira para probar la orquestacion: ejecuta la definicion real (infra/proceso.asl.json) con el codigo real de
la funcion (lambda/operacion). El reloj es falso: las esperas no tardan. Solo entiende lo que usa esa definicion; que AWS la
entienda igual se comprobo aparte con validate-state-machine-definition y test-state."""
import datetime as dt
import importlib.util
import io
import json
import pathlib
import re
import sys
import types

RAIZ = pathlib.Path(__file__).parents[1]
DEFINICION = json.loads((RAIZ / "infra/proceso.asl.json").read_text(encoding="utf-8"))
MAQUINA = "arn:aws:states:us-east-2:1:stateMachine:floricola-proceso"
JOBS_CON_BASE = {"cdc-a-bronze", "origen-a-auditoria"}


class ClientError(Exception):
    def __init__(self, codigo):
        super().__init__(codigo)
        self.response = {"Error": {"Code": codigo}}


class FalloDePaso(Exception):
    def __init__(self, error, causa=""):
        super().__init__(error)
        self.error, self.causa = error, causa


# ---------- interprete minimo de Amazon States Language ----------
def leer(ruta, dato, variables, contexto):
    if ruta.startswith("States.MathAdd("):
        a, b = ruta[len("States.MathAdd("):-1].split(",")
        return leer(a.strip(), dato, variables, contexto) + int(b)
    if ruta.startswith("$$."):
        actual, resto = contexto, ruta[3:]
    elif ruta == "$" or ruta.startswith("$."):
        actual, resto = dato, ruta[2:]
    else:
        nombre, _, resto = ruta[1:].partition(".")
        actual = variables[nombre]
    for parte in re.findall(r"[^.\[\]]+", resto):
        actual = actual[int(parte)] if isinstance(actual, list) else actual[parte]
    return actual


def plantilla(p, *entorno):
    if isinstance(p, dict):
        return {k.removesuffix(".$"): leer(v, *entorno) if k.endswith(".$") else plantilla(v, *entorno) for k, v in p.items()}
    return p


def guardar(estado, dato, resultado):
    destino = estado.get("ResultPath", "$")
    if destino is None:
        return dato
    return resultado if destino == "$" else {**dato, destino[2:]: resultado}


def cumple(regla, *entorno):
    valor = leer(regla["Variable"], *entorno)
    if "StringEquals" in regla:
        return valor == regla["StringEquals"]
    if "BooleanEquals" in regla:
        return valor is regla["BooleanEquals"]
    return valor >= regla["NumericGreaterThanEquals"]


def ejecutar(definicion, dato, corrida, tarea, esperar):
    """Devuelve (estado final, error, causa, estados recorridos)."""
    variables, contexto, recorrido = {}, {"Execution": {"Name": corrida}}, []
    nombre = definicion["StartAt"]
    while True:
        e = definicion["States"][nombre]
        recorrido.append(nombre)
        assert len(recorrido) < 2000, "la definicion no termina"
        entorno = (dato, variables, contexto)
        if e["Type"] == "Succeed":
            return "SUCCEEDED", None, None, recorrido
        if e["Type"] == "Fail":
            error = leer(e["ErrorPath"], *entorno) if "ErrorPath" in e else e["Error"]
            return "FAILED", error, leer(e["CausePath"], *entorno) if "CausePath" in e else e["Cause"], recorrido
        if e["Type"] == "Choice":
            nombre = next((c["Next"] for c in e["Choices"] if cumple(c, *entorno)), e["Default"])
            continue
        asignar, siguiente = e.get("Assign", {}), e["Next"]
        if e["Type"] == "Wait":
            esperar(e["Seconds"])
        elif e["Type"] == "Pass":
            dato = guardar(e, dato, e["Result"]) if "Result" in e else dato
        else:
            try:
                r = tarea(e["Resource"], plantilla(e["Parameters"], *entorno))
                r = plantilla(e["ResultSelector"], r, variables, contexto) if "ResultSelector" in e else r
                dato = guardar(e, dato, r)
            except FalloDePaso as f:
                (c,) = e["Catch"]
                assert c["ErrorEquals"] == ["States.ALL"]
                dato, asignar, siguiente = guardar(c, dato, {"Error": f.error, "Cause": f.causa}), c.get("Assign", {}), c["Next"]
        variables = {**variables, **plantilla(asignar, dato, variables, contexto)}
        nombre = siguiente


# ---------- los servicios ----------
class Mundo:
    def __init__(self, monkeypatch):
        self.ahora = dt.datetime(2027, 1, 4, 15, 0, tzinfo=dt.timezone.utc)
        self.objetos, self.n = {}, 0                   # clave: (contenido, etag, fecha)
        self.base, self.cambio = "stopped", None       # cambio: (hora, estado al que pasa)
        self.enciende = self.apaga = True              # False: se queda a medias para siempre
        self.fallos = {}                               # paso: lista de mensajes; cada uno hace fallar una corrida
        self.pasos, self.correos, self.corridas = [], [], {}
        self.silver, self.cuarentena, self.sin_pais = [], [], 0      # cuarentena: (tabla, motivo, filas)
        self.rechazos_de_arranque = 0                  # cuantas veces falla start_execution
        self.athena = "SUCCEEDED"
        self.durante = {}                              # job: funcion que se ejecuta mientras corre
        self.poner("auditoria/origen/clientes/a.parquet", avisar=False)
        self.poner("auditoria/floricola_auditoria.db/resumen/a.parquet", avisar=False)
        for modulo, contenido in {"boto3": {"client": lambda s: getattr(self, "c_" + s)()}, "botocore": {},
                                  "botocore.exceptions": {"ClientError": ClientError}}.items():
            monkeypatch.setitem(sys.modules, modulo, types.SimpleNamespace(**contenido))
        for k, v in {"CUBO": "cubo", "TEMA": "tema", "MAQUINA": MAQUINA}.items():
            monkeypatch.setenv(k, v)
        spec = importlib.util.spec_from_file_location("operacion", RAIZ / "lambda/operacion/lambda_function.py")
        self.f = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.f)
        self.f.ahora, self.f.time = (lambda: self.ahora), types.SimpleNamespace(sleep=self.esperar)

    def esperar(self, segundos):
        self.ahora += dt.timedelta(seconds=segundos)

    # S3
    def poner(self, clave, contenido=b"", avisar=True):
        self.n += 1
        self.objetos[clave] = (contenido, f"e{self.n}", self.ahora)
        # los mismos filtros que infra/avisos_s3.py pone en el bucket
        if avisar and (clave.startswith("cuarentena/excel/") or (clave.startswith("bronze/excel_csv/") and clave.endswith(".csv"))):
            return self.f.lambda_handler({"Records": [{"s3": {"object": {"key": clave}}}]}, None)

    def _put(self, Bucket, Key, Body, IfMatch=None, IfNoneMatch=None):
        hay = self.objetos.get(Key)
        if (IfNoneMatch and hay) or (IfMatch and (not hay or hay[1] != IfMatch)):
            raise ClientError("PreconditionFailed")
        self.poner(Key, Body)

    def _get(self, Bucket, Key):
        if Key not in self.objetos:
            raise ClientError("NoSuchKey")
        c, etag, fecha = self.objetos[Key]
        return {"Body": io.BytesIO(c), "ETag": etag, "LastModified": fecha}

    def _borrar(self, claves):
        for c in claves:
            del self.objetos[c]
        return {}

    def c_s3(self):
        paginar = lambda Bucket, Prefix: [{"Contents": [{"Key": k, "LastModified": v[2]} for k, v in self.objetos.items() if k.startswith(Prefix)]}]
        return types.SimpleNamespace(put_object=self._put, get_object=self._get, delete_object=lambda Bucket, Key: self._borrar([Key]),
                                     delete_objects=lambda Bucket, Delete: self._borrar([o["Key"] for o in Delete["Objects"]]),
                                     get_paginator=lambda _: types.SimpleNamespace(paginate=paginar))

    # los demas servicios que usa la funcion
    def c_glue(self):
        return types.SimpleNamespace(get_job_runs=lambda JobName, MaxResults: {"JobRuns": [{"StartedOn": x} for x in self.silver]})

    def estado_base(self):
        if self.cambio and self.ahora >= self.cambio[0]:
            self.base, self.cambio = self.cambio[1], None
        return self.base

    def c_rds(self):
        return types.SimpleNamespace(describe_db_instances=lambda DBInstanceIdentifier: {"DBInstances": [{"DBInstanceStatus": self.estado_base()}]})

    def c_sns(self):
        def publish(TopicArn, Subject, Message):
            assert Subject.isascii() and len(Subject) < 100 and "\n" not in Subject      # lo exige SNS
            self.correos.append((Subject, Message))
        return types.SimpleNamespace(publish=publish)

    def c_athena(self):
        fila = lambda: {"ResultSet": {"Rows": [{"Data": []}] + [{"Data": [{"VarCharValue": str(c)} for c in f]}
                                                                for f in [("", "", self.sin_pais), *self.cuarentena]]}}
        return types.SimpleNamespace(start_query_execution=lambda **_: {"QueryExecutionId": "q"}, get_query_results=lambda **_: fila(),
                                     get_query_execution=lambda **_: {"QueryExecution": {"Status": {"State": self.athena}}})

    def c_stepfunctions(self):
        def describir(executionArn):
            nombre = executionArn.rsplit(":", 1)[1]
            if nombre not in self.corridas:
                raise ClientError("ExecutionDoesNotExist")
            return {"status": self.corridas[nombre]["estado"]}

        def arrancar(stateMachineArn, name, input):
            if self.rechazos_de_arranque:
                self.rechazos_de_arranque -= 1
                raise ClientError("ThrottlingException")
            assert name not in self.corridas
            assert not [c for c, v in self.corridas.items() if v["estado"] == "RUNNING"], "dos corridas a la vez"
            self.corridas[name] = {"estado": "RUNNING", "entrada": json.loads(input), "corrio": False}
        return types.SimpleNamespace(describe_execution=describir, start_execution=arrancar)

    # ---------- lo que hace cada paso de la definicion ----------
    def _fallar_si_toca(self, paso, job=None):
        if self.fallos.get(paso):
            mensaje = self.fallos[paso].pop(0)
            if job is None or mensaje.startswith("API:"):
                raise FalloDePaso(mensaje.removeprefix("API:"), "")
            raise FalloDePaso("States.TaskFailed", json.dumps({"Id": "jr_1", "JobName": job, "JobRunState": "FAILED", "ErrorMessage": mensaje}))

    def tarea(self, recurso, p):
        servicio = recurso.split(":::")[1]
        if servicio == "glue:startJobRun.sync":
            job = p["JobName"]
            self.pasos.append(job)
            if job in JOBS_CON_BASE:
                assert self.estado_base() == "available", f"{job} corrio con la base en {self.base}"
            if not (self.fallos.get(job) or [""])[0].startswith("API:") and job == "bronze-a-silver":
                self.silver.append(self.ahora)
            self.esperar(60)
            self.durante.pop(job, lambda: None)()
            self._fallar_si_toca(job, job)
            return {}
        if servicio == "lambda:invoke":
            carga = p["Payload"]
            if carga["accion"] not in ("turno", "clasificar"):
                self.pasos.append(carga["accion"])
            self._fallar_si_toca(carga["accion"])
            try:
                return {"Payload": json.loads(json.dumps(self.f.lambda_handler(carga, None)))}
            except Exception as e:
                raise FalloDePaso(type(e).__name__, json.dumps({"errorMessage": str(e)}))
        accion = servicio.rsplit(":", 1)[1]
        assert p == {"DbInstanceIdentifier": "floricola-db"}
        if accion != "describeDBInstances":
            self.pasos.append({"startDBInstance": "encender", "stopDBInstance": "apagar"}[accion])
            self._fallar_si_toca(self.pasos[-1])
            if accion == "startDBInstance":
                self.base, self.cambio = "starting", (self.ahora + dt.timedelta(minutes=3), "available") if self.enciende else None
            else:
                self.base, self.cambio = "stopping", (self.ahora + dt.timedelta(minutes=4), "stopped") if self.apaga else None
        else:
            self._fallar_si_toca("consultar")
        return {"DbInstances": [{"DbInstanceStatus": self.estado_base()}]}

    # ---------- para las pruebas ----------
    def correr_todo(self):
        """Corre lo que este arrancado y lo que eso deje pendiente. Devuelve los nombres, en orden."""
        hechas = []
        while pendientes := [c for c, v in self.corridas.items() if not v["corrio"]]:
            (nombre,) = pendientes
            assert len(hechas) < 10, "las corridas se llaman unas a otras sin fin"
            v = self.corridas[nombre]
            v["corrio"] = True
            estado, error, causa, v["recorrido"] = ejecutar(DEFINICION, v["entrada"], nombre, self.tarea, self.esperar)
            self.terminar(nombre, estado, error, causa)
            hechas.append(nombre)
        return hechas

    def terminar(self, nombre, estado, error=None, causa=None):
        self.corridas[nombre].update(estado=estado, corrio=True)
        self.esperar(2)
        self.f.lambda_handler({"source": "aws.states", "detail": {"name": nombre, "status": estado, "error": error, "cause": causa}}, None)

    def pedir(self, origen):
        return self.f.lambda_handler({"accion": "arrancar", "origen": origen}, None)

    def barrido(self):
        return self.f.lambda_handler({"accion": "barrido"}, None)
