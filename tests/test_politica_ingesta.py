"""El rol de ingesta (erp-a-bronze, cdc-a-bronze) no toca silver, excel ni cuarentena,
y solo escribe o borra donde hace falta."""
import json
import pathlib

POLITICA = pathlib.Path(__file__).parents[1] / "infra/politica-ingesta.json"
LAKE = "arn:aws:s3:::fuyu-floricola-lake-wladi"


def recursos(accion):
    salida = set()
    for s in json.loads(POLITICA.read_text(encoding="utf-8"))["Statement"]:
        acciones = [s["Action"]] if isinstance(s["Action"], str) else s["Action"]
        if accion in acciones:
            r = [s["Resource"]] if isinstance(s["Resource"], str) else s["Resource"]
            salida |= {x.removeprefix(LAKE + "/") for x in r}
    return salida


def test_lee_codigo_y_lee_escribe_bronze_y_control():
    assert recursos("s3:GetObject") == {"scripts/*", "bronze/erp/*", "bronze/cdc/*", "control/*"}


def test_escribe_solo_en_bronze_erp_cdc_y_control():
    assert recursos("s3:PutObject") == {"bronze/erp/*", "bronze/cdc/*", "control/*"}


def test_borra_solo_en_bronze_erp_y_cdc():
    assert recursos("s3:DeleteObject") == {"bronze/erp/*", "bronze/cdc/*"}


def test_no_toca_silver_excel_ni_cuarentena():
    todos = recursos("s3:GetObject") | recursos("s3:PutObject") | recursos("s3:DeleteObject")
    for prohibido in ("silver", "excel", "excel_csv", "cuarentena"):
        assert not any(r.startswith(prohibido) or r.startswith("bronze/" + prohibido) for r in todos), prohibido


def test_listar_solo_los_prefijos_permitidos():
    listado = [s for s in json.loads(POLITICA.read_text(encoding="utf-8"))["Statement"]
               if s["Action"] == "s3:ListBucket"]
    assert len(listado) == 1 and listado[0]["Resource"] == LAKE
    assert set(listado[0]["Condition"]["StringLike"]["s3:prefix"]) == {
        "scripts/*", "bronze/erp/*", "bronze/cdc/*", "control/*"}
