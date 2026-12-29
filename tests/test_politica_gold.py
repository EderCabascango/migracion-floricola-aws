"""El rol de gold lee codigo, configuracion y silver, y solo escribe en gold (archivos y catalogo)."""
import json
import pathlib

SENTENCIAS = json.loads((pathlib.Path(__file__).parents[1] / "infra/politica-gold.json").read_text(encoding="utf-8"))["Statement"]
LAKE = "arn:aws:s3:::fuyu-floricola-lake-wladi"
lista = lambda x: [x] if isinstance(x, str) else x


def recursos(accion):
    return {r.removeprefix(LAKE + "/").split(":", 5)[-1] for s in SENTENCIAS if accion in lista(s["Action"]) for r in lista(s["Resource"])}


def test_archivos_lee_silver_y_configuracion_y_solo_escribe_en_gold():
    assert recursos("s3:GetObject") == {"scripts/*", "config/*", "silver/*", "gold/*"}
    assert recursos("s3:PutObject") == recursos("s3:DeleteObject") == {"gold/*"}
    listar = [s for s in SENTENCIAS if s["Action"] == "s3:ListBucket"]
    assert len(listar) == 1 and set(listar[0]["Condition"]["StringLike"]["s3:prefix"]) == {"scripts/*", "config/*", "silver/*", "gold/*"}


def test_catalogo_solo_cambia_gold():
    for accion in ("glue:CreateDatabase", "glue:CreateTable", "glue:UpdateTable"):
        assert recursos(accion) == {"catalog", "database/floricola_gold", "table/floricola_gold/*"}, accion


def test_sin_comodines_ni_permisos_de_mas():
    permitidas = {"s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:ListBucket", "glue:GetDatabase", "glue:GetTable",
                  "glue:GetTables", "glue:CreateDatabase", "glue:CreateTable", "glue:UpdateTable",
                  "logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"}
    assert {a for s in SENTENCIAS for a in lista(s["Action"])} == permitidas
    assert all(r != "*" and s["Effect"] == "Allow" for s in SENTENCIAS for r in lista(s["Resource"]))
