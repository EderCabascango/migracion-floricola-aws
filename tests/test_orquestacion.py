"""Crear y borrar la fase 4 con un 'aws' de mentira que recuerda que existe. No toca AWS."""
import copy
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

from mundo import RAIZ

spec = importlib.util.spec_from_file_location("avisos_s3", RAIZ / "infra/avisos_s3.py")
avisos = importlib.util.module_from_spec(spec)
spec.loader.exec_module(avisos)

CUENTA = "1" * 12
FUNCION = f"arn:aws:lambda:us-east-2:{CUENTA}:function:floricola-operacion"
# la forma de lo que hoy hay en el bucket (leido el 30 de diciembre de 2026), sin el numero de cuenta
ACTUAL = {"LambdaFunctionConfigurations": [{
    "Id": "el-de-siempre", "LambdaFunctionArn": f"arn:aws:lambda:us-east-2:{CUENTA}:function:excel-a-csv", "Events": ["s3:ObjectCreated:*"],
    "Filter": {"Key": {"FilterRules": [{"Name": "Prefix", "Value": "bronze/excel/"}, {"Name": "Suffix", "Value": ".xlsx"}]}}}]}


# ---------- avisos del bucket ----------
def test_poner_conserva_lo_que_habia_y_repetirlo_no_duplica():
    antes = {**copy.deepcopy(ACTUAL), "QueueConfigurations": [{"Id": "otro"}], "EventBridgeConfiguration": {}}
    nueva = avisos.poner(antes, FUNCION)
    assert nueva["LambdaFunctionConfigurations"][0] == ACTUAL["LambdaFunctionConfigurations"][0]
    assert nueva["QueueConfigurations"] == [{"Id": "otro"}] and nueva["EventBridgeConfiguration"] == {}
    assert len(nueva["LambdaFunctionConfigurations"]) == 3 and avisos.poner(nueva, FUNCION) == nueva
    assert avisos.quitar(nueva) == antes


def test_funciona_en_un_bucket_sin_avisos():
    assert avisos.quitar(avisos.poner({}, FUNCION)) == {}


def test_la_salida_de_un_proceso_no_lo_vuelve_a_disparar():
    """Lo que escribe el proceso no cumple ningun filtro nuestro, y lo que escribe excel-a-csv no la dispara a ella."""
    dispara = lambda clave, filtro: clave.startswith(filtro[0]) and clave.endswith(filtro[1])
    escribe_el_proceso = ["bronze/cdc/fecha_carga=x/a.parquet", "silver/x.parquet", "gold/x.parquet", "auditoria/origen/x.parquet",
                          "control/cdc_ultimo.txt", "control/orquestacion/turno.txt", "athena/x.csv", "athena/x.csv.metadata"]
    assert not any(dispara(c, f) for c in escribe_el_proceso for f in avisos.NUESTROS.values())
    de_siempre = ("bronze/excel/", ".xlsx")
    assert not any(dispara(c, de_siempre) for c in ("bronze/excel_csv/cosecha/a.csv", "cuarentena/excel/cosecha/a.xlsx"))
    # S3 rechaza dos avisos cuyos filtros se pisan
    prefijos = [de_siempre[0]] + [p for p, _ in avisos.NUESTROS.values()]
    assert not any(a != b and a.startswith(b) for a in prefijos for b in prefijos)


def test_si_el_bucket_no_queda_como_se_espera_restaura_lo_anterior(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    escritas, lecturas = [], iter([ACTUAL, {}])          # la segunda lectura perdio todo
    monkeypatch.setattr(avisos, "leer", lambda: next(lecturas))
    monkeypatch.setattr(avisos, "escribir", escritas.append)
    with pytest.raises(SystemExit, match="restauro"):
        avisos.main("poner", FUNCION)
    assert escritas[-1] == ACTUAL


# ---------- crear y borrar ----------
FALSO = r'''#!%s
import json, os, pathlib, sys
a = sys.argv[1:]
d = pathlib.Path(os.environ["ESTADO"]); f = d / "estado.json"
e = json.loads(f.read_text()) if f.exists() else {"hay": [], "avisos": json.loads(os.environ["AVISOS"]), "horarios": {}, "permisos": []}
with open(d / "llamadas", "a") as h: h.write(json.dumps(a) + "\n")
op = lambda n: a[a.index(n) + 1] if n in a else None
serv, acc = a[0], a[1]
nombre = next((op(n).split(":")[-1] for n in ("--function-name", "--state-machine-arn", "--topic-arn", "--log-group-name", "--role-name", "--rule", "--name") if op(n)), "")
clave = serv + "/" + nombre; salida = ""; codigo = 0
if acc == "get-caller-identity": salida = "%s"
elif acc == "get-bucket-notification-configuration": salida = json.dumps(e["avisos"])
elif acc == "put-bucket-notification-configuration": e["avisos"] = json.loads(op("--notification-configuration"))
elif acc == "list-executions": salida = os.environ.get("EN_CURSO", "")
elif acc == "subscribe": e["hay"].append("correo/" + op("--notification-endpoint"))
elif acc == "list-subscriptions-by-topic": salida = "\n".join(h[7:] for h in e["hay"] if h.startswith("correo/") and h[7:] in op("--query"))
elif acc == "add-permission": e["permisos"].append(op("--statement-id"))
elif acc == "get-policy": salida = json.dumps([{"Sid": p} for p in e["permisos"]], separators=(",", ":"))
elif acc in ("create-schedule", "update-schedule"):
    codigo = int((clave in e["hay"]) != (acc == "update-schedule")); e["horarios"][nombre] = op("--state")
    e["hay"] += [clave] * (clave not in e["hay"])
elif acc == "get-schedule": codigo = int(clave not in e["hay"]); salida = e["horarios"].get(nombre, "")
elif acc.startswith("create-") or acc == "put-rule":
    codigo = int(clave in e["hay"] and serv not in ("sns", "events")); e["hay"] += [clave] * (clave not in e["hay"])
elif acc in ("get-role", "get-function", "describe-state-machine"): codigo = int(clave not in e["hay"])
elif acc.startswith("delete-") and acc not in ("delete-role-policy", "delete-alarms"):
    codigo = int(clave not in e["hay"]); e["hay"] = [h for h in e["hay"] if h != clave]
f.write_text(json.dumps(e)); print(salida); sys.exit(codigo)
'''


@pytest.fixture
def nube(tmp_path):
    """Copia del repositorio (el despliegue escribe en salida/) y un aws falso. Devuelve una funcion que corre desplegar.sh."""
    if os.name == "nt":
        pytest.skip("se prueba en Docker (Linux)")
    for carpeta in ("infra", "lambda"):
        shutil.copytree(RAIZ / carpeta, tmp_path / "repo" / carpeta)
    falso = tmp_path / "aws"
    falso.write_text(FALSO % (sys.executable, CUENTA))
    falso.chmod(0o755)

    def correr(*args, bien=True, **ambiente):
        (tmp_path / "llamadas").unlink(missing_ok=True)
        r = subprocess.run(["bash", "infra/desplegar.sh", *args], cwd=tmp_path / "repo", capture_output=True, text=True, env={
            **os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "ESTADO": str(tmp_path), "AVISOS": json.dumps(ACTUAL), "ESPERA": "0", **ambiente})
        assert (r.returncode == 0) == bien, r.stdout + r.stderr
        archivo = tmp_path / "llamadas"
        llamadas = [json.loads(x) for x in archivo.read_text().splitlines()] if archivo.exists() else []
        estado = json.loads((tmp_path / "estado.json").read_text()) if (tmp_path / "estado.json").exists() else {}
        return r.stdout, llamadas, estado
    return correr


def test_crear_deja_todo_sin_ejecutar_nada_y_el_horario_diario_apagado(nube):
    _, llamadas, e = nube("orquestacion", "alguien@ejemplo.com")
    assert set(e["hay"]) == {
        "sns/floricola-alertas", "correo/alguien@ejemplo.com", "iam/floricola-operacion-lambda", "iam/floricola-proceso-sfn",
        "iam/floricola-horario-scheduler", "logs//aws/lambda/floricola-operacion", "lambda/floricola-operacion",
        "stepfunctions/floricola-proceso", "events/floricola-fin-de-corrida", "scheduler/floricola-diario", "scheduler/floricola-barrido"}
    assert e["horarios"] == {"floricola-diario": "DISABLED", "floricola-barrido": "ENABLED"}
    assert e["avisos"] == avisos.poner(ACTUAL, FUNCION)
    acciones = {c[1] for c in llamadas}
    assert not acciones & {"start-execution", "start-job-run", "start-db-instance", "invoke", "authorize-security-group-ingress"}
    diario = next(c for c in llamadas if c[1] == "create-schedule" and "floricola-diario" in c)
    assert diario[diario.index("--schedule-expression-timezone") + 1] == "America/Guayaquil"
    assert json.loads(json.loads(diario[diario.index("--target") + 1])["Input"]) == {"accion": "arrancar", "origen": "base"}
    proceso = next(c for c in llamadas if c[1] == "create-state-machine")
    assert proceso[proceso.index("--type") + 1] == "STANDARD"


def test_volver_a_crear_actualiza_sin_duplicar_y_respeta_el_horario(nube):
    _, _, antes = nube("orquestacion", "alguien@ejemplo.com")
    nube("horario", "diario", "ENABLED")
    _, llamadas, e = nube("orquestacion", "alguien@ejemplo.com")
    assert sorted(e["hay"]) == sorted(antes["hay"]) and e["permisos"] == antes["permisos"] and e["avisos"] == antes["avisos"]
    assert e["horarios"]["floricola-diario"] == "ENABLED"
    assert "subscribe" not in {c[1] for c in llamadas}


def test_borrar_quita_todo_y_deja_el_aviso_de_siempre(nube):
    nube("orquestacion", "alguien@ejemplo.com")
    _, llamadas, e = nube("orquestacion-borrar")
    assert [h for h in e["hay"] if not h.startswith("correo/")] == [] and e["avisos"] == ACTUAL
    assert [c[2] for c in llamadas if c[:2] == ["s3", "rm"]] == ["s3://fuyu-floricola-lake-wladi/control/orquestacion/"]
    # ni los jobs, ni la base, ni la funcion de los Excel
    assert not [c for c in llamadas if c[1] in ("delete-job", "delete-db-instance") or (c[1].startswith("delete-") and "excel-a-csv" in c)]


def test_no_borra_con_una_corrida_en_curso(nube):
    nube("orquestacion", "alguien@ejemplo.com")
    salida, llamadas, e = nube("orquestacion-borrar", bien=False, EN_CURSO="base-1")
    assert "corrida en curso" in salida and "stepfunctions/floricola-proceso" in e["hay"]
    assert not [c for c in llamadas if c[1].startswith("delete-")]


@pytest.mark.parametrize("correo", [[], ["sin-arroba"]])
def test_sin_correo_no_crea_nada(nube, correo):
    _, _, e = nube("orquestacion", *correo, bien=False)
    assert not e.get("hay")


def test_ni_correos_ni_numeros_de_cuenta_en_lo_que_se_publica():
    for carpeta in ("infra", "lambda", "docs", "config", ".github"):
        for ruta in (RAIZ / carpeta).rglob("*"):
            if ruta.is_file() and ruta.suffix in (".sh", ".py", ".json", ".md", ".yml"):
                texto = ruta.read_text(encoding="utf-8")
                assert not re.search(r"arn:aws:[a-z0-9-]*:[a-z0-9-]*:\d{12}\b", texto), ruta
                assert not re.search(r"[\w.]+@(gmail|hotmail|outlook|yahoo)\.", texto), ruta
