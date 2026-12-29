"""La recarga confirma solo si todo cuadra y no escribe en otras tablas. Usa una base simulada, no PostgreSQL."""
import importlib.util
import pathlib

import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("recargar_cosecha", RAIZ / "sql/recargar_cosecha.py")
recarga = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recarga)


class BaseSimulada:
    def __init__(self, pierde=None, huerfanas=0, cambia=None):
        self.filas = {t: 9 for t in recarga.TABLAS + recarga.INTACTAS}
        self.pierde, self.huerfanas, self.cambia = pierde, huerfanas, cambia
        self.escritas, self.final, self.rowcount = [], None, 0

    def cursor(self):
        return self

    def execute(self, sql):
        if sql.startswith("delete from "):
            tabla = sql.split()[2]
            self.escritas.append(tabla)
            self.rowcount, self.filas[tabla] = self.filas[tabla], 0
        elif " left join " in sql:
            self.valor = self.huerfanas
        elif sql.startswith("select count(*)"):
            self.valor = self.filas[sql.split()[3]]

    def copy_expert(self, sql, archivo):
        tabla = sql.split()[1]
        self.escritas.append(tabla)
        self.filas[tabla] = len(archivo.readlines()) - 1 - (tabla == self.pierde)
        if self.cambia:
            self.filas[self.cambia] += 1

    def fetchone(self):
        return (self.valor,)

    def commit(self):
        self.final = "commit"

    def rollback(self):
        self.final = "rollback"


@pytest.fixture
def carpeta(tmp_path):
    for t in recarga.TABLAS:
        (tmp_path / f"{t}.csv").write_text("id,empresa_id\n1,1\n2,1\n", encoding="utf-8")
    return tmp_path


def test_confirma_y_solo_escribe_en_las_cuatro_tablas(carpeta):
    base = BaseSimulada()
    recarga.recargar(base, carpeta)
    assert base.final == "commit"
    assert set(base.escritas) == {"recepciones", "recepcion_lineas", "lotes", "recepcion_devoluciones"}


@pytest.mark.parametrize("falla", [{"pierde": "lotes"}, {"huerfanas": 3}, {"cambia": "cambios"}])
def test_deshace_si_algo_no_cuadra(carpeta, falla):
    base = BaseSimulada(**falla)
    with pytest.raises(RuntimeError):
        recarga.recargar(base, carpeta)
    assert base.final == "rollback"


def test_el_perfil_es_opcional():
    assert "--profile" not in recarga.comando_servidor()
    assert recarga.comando_servidor("floricola")[-2:] == ["--profile", "floricola"]
