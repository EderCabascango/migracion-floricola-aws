"""El rol de silver lee el codigo, la configuracion y bronze, y solo escribe en silver."""
import json
import pathlib

POLITICA = pathlib.Path(__file__).parents[1] / "infra/politica-silver.json"
LAKE = "arn:aws:s3:::fuyu-floricola-lake-wladi/"


def recursos(accion):
    salida = set()
    for s in json.loads(POLITICA.read_text(encoding="utf-8"))["Statement"]:
        acciones = [s["Action"]] if isinstance(s["Action"], str) else s["Action"]
        if accion in acciones:
            r = [s["Resource"]] if isinstance(s["Resource"], str) else s["Resource"]
            salida |= {x.removeprefix(LAKE) for x in r}
    return salida


def test_lee_codigo_configuracion_bronze_y_silver():
    assert recursos("s3:GetObject") == {"scripts/*", "config/*", "bronze/*", "silver/*"}


def test_solo_escribe_y_borra_en_silver():
    assert recursos("s3:PutObject") == {"silver/*"}
    assert recursos("s3:DeleteObject") == {"silver/*"}
