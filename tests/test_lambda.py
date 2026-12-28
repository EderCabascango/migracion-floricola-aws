import importlib.util
import io
import pathlib
import sys
import types

import openpyxl

RUTA = pathlib.Path(__file__).parents[1] / "lambda/excel_a_csv/lambda_function.py"


class S3Falso:
    def __init__(self, cuerpo):
        self.cuerpo, self.escrito = cuerpo, {}

    def get_object(self, **_):
        return {"Body": io.BytesIO(self.cuerpo)}

    def put_object(self, Bucket, Key, Body):
        self.escrito[Key] = Body


def ejecutar(monkeypatch, cabecera):
    libro = openpyxl.Workbook()
    libro.active.append(cabecera)
    libro.active.append(["2024-01-02", "Cultivo Demo 1", "Freedom", 50, 100])
    datos = io.BytesIO()
    libro.save(datos)
    s3 = S3Falso(datos.getvalue())
    monkeypatch.setitem(sys.modules, "boto3", types.SimpleNamespace(client=lambda _: s3))
    spec = importlib.util.spec_from_file_location("funcion", RUTA)
    funcion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(funcion)
    clave = "bronze/excel/cosecha/fecha_carga=x/a.xlsx"
    funcion.lambda_handler({"Records": [{"s3": {"bucket": {"name": "b"}, "object": {"key": clave}}}]}, None)
    return s3.escrito


def test_excel_correcto_se_convierte(monkeypatch):
    escrito = ejecutar(monkeypatch, ["Fecha", "Finca", "Variedad", "Largo", "Tallos"])
    assert list(escrito) == ["bronze/excel_csv/cosecha/fecha_carga=x/a.csv"]


def test_excel_con_otras_columnas_va_a_cuarentena(monkeypatch):
    escrito = ejecutar(monkeypatch, ["Dia", "Finca"])
    assert list(escrito) == ["cuarentena/excel/cosecha/fecha_carga=x/a.xlsx"]
