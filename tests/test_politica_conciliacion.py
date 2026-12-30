"""El rol de la conciliacion lee la base y las tres capas, y solo escribe en auditoria (archivos y catalogo)."""
import json

from conftest import RAIZ

SENTENCIAS = json.loads((RAIZ / "infra/politica-conciliacion.json").read_text(encoding="utf-8"))["Statement"]
LAKE = "arn:aws:s3:::fuyu-floricola-lake-wladi"
lista = lambda x: [x] if isinstance(x, str) else x
CAPAS = {"scripts/*", "config/*", "bronze/*", "silver/*", "gold/*", "auditoria/*"}


def recursos(accion):
    return {r.removeprefix(LAKE + "/").split(":", 5)[-1] for s in SENTENCIAS if accion in lista(s["Action"]) for r in lista(s["Resource"])}


def test_archivos_lee_las_capas_y_solo_escribe_en_auditoria():
    assert recursos("s3:GetObject") == CAPAS
    assert recursos("s3:PutObject") == recursos("s3:DeleteObject") == {"auditoria/*"}
    (listar,) = [s for s in SENTENCIAS if s["Action"] == "s3:ListBucket"]
    assert set(listar["Condition"]["StringLike"]["s3:prefix"]) == CAPAS


def test_catalogo_solo_cambia_auditoria():
    for accion in ("glue:CreateDatabase", "glue:CreateTable", "glue:UpdateTable"):
        assert recursos(accion) == {"catalog", "database/floricola_auditoria", "table/floricola_auditoria/*"}, accion


def test_solo_usa_la_conexion_que_ya_existe():
    assert recursos("glue:GetConnection") == {"catalog", "connection/rds-floricola"}


def test_no_abre_puertos_ni_enciende_la_base():
    acciones = {a for s in SENTENCIAS for a in lista(s["Action"])}
    assert not any("*" in a or a.startswith(("rds:", "iam:")) or "Authorize" in a or "SecurityGroupI" in a for a in acciones)
    # "*" solo donde AWS no permite otra cosa: las consultas de red
    assert all(a.startswith("ec2:Describe") for s in SENTENCIAS if "*" in lista(s["Resource"]) for a in lista(s["Action"]))
    assert {a for a in acciones if a.startswith("ec2:") and "Describe" not in a} == {
        "ec2:CreateNetworkInterface", "ec2:DeleteNetworkInterface", "ec2:CreateTags", "ec2:DeleteTags"}
