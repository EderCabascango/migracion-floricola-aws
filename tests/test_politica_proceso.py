"""Los tres roles de la fase 4: el proceso, la funcion de operacion y el horario. Solo estos jobs, esta base y este tema."""
import json

from mundo import DEFINICION, RAIZ

LAKE = "arn:aws:s3:::fuyu-floricola-lake-wladi"
lista = lambda x: [x] if isinstance(x, str) else x
politica = lambda nombre: json.loads((RAIZ / f"infra/politica-{nombre}.json").read_text(encoding="utf-8"))["Statement"]


def permisos(nombre):
    """{accion: recursos}, sin la parte fija del ARN."""
    salida = {}
    for s in politica(nombre):
        assert s["Effect"] == "Allow"
        for a in lista(s["Action"]):
            salida.setdefault(a, set()).update(r.removeprefix(LAKE + "/").split(":us-east-2:*:")[-1] for r in lista(s["Resource"]))
    return salida


def test_ningun_permiso_usa_comodines_de_accion_ni_todos_los_recursos():
    for nombre in ("proceso", "operacion", "horario"):
        for accion, recursos in permisos(nombre).items():
            assert "*" not in accion and "*" not in recursos, accion
            assert not accion.startswith(("iam:", "ec2:")) and "Delete" not in accion.replace("s3:DeleteObject", "")


def test_el_proceso_solo_corre_sus_jobs_y_solo_maneja_su_base():
    p = permisos("proceso")
    tareas = [e for e in DEFINICION["States"].values() if e["Type"] == "Task"]
    jobs = {f"job/{e['Parameters']['JobName']}" for e in tareas if ":glue:" in e["Resource"]}
    assert p == {**{a: jobs for a in ("glue:StartJobRun", "glue:GetJobRun", "glue:GetJobRuns", "glue:BatchStopJobRun")},
                 **{a: {"db:floricola-db"} for a in ("rds:DescribeDBInstances", "rds:StartDBInstance", "rds:StopDBInstance")},
                 "lambda:InvokeFunction": {"function:floricola-operacion"}}


def test_la_funcion_solo_borra_la_copia_del_origen_y_sus_pedidos():
    p = permisos("operacion")
    assert p["s3:DeleteObject"] == {"auditoria/origen/*", "control/orquestacion/pedido_*"}
    assert p["s3:PutObject"] == {"control/orquestacion/*", "athena/*"}
    # de los datos solo lee las dos tablas de control de silver
    assert {r for r in p["s3:GetObject"] if r.startswith(("silver", "gold", "bronze", "auditoria"))} == {
        "silver/floricola_silver.db/cuarentena/*", "silver/floricola_silver.db/avisos/*"}


def test_la_funcion_arranca_solo_este_proceso_avisa_solo_en_su_tema_y_no_maneja_la_base():
    p = permisos("operacion")
    assert p["states:StartExecution"] == {"stateMachine:floricola-proceso"}
    assert p["sns:Publish"] == {"floricola-alertas"}
    assert {a for a in p if a.startswith(("rds:", "glue:"))} == {"rds:DescribeDBInstances", "glue:GetJobRuns", "glue:GetDatabase", "glue:GetTable"}


def test_el_horario_solo_llama_a_la_funcion():
    assert permisos("horario") == {"lambda:InvokeFunction": {"function:floricola-operacion"}}
