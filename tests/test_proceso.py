"""Orden de los pasos, reintentos, apagado de la base, una sola corrida a la vez y correos."""
import datetime as dt
import json

import pytest

from mundo import DEFINICION, RAIZ, Mundo, ejecutar

BASE = ["encender", "cdc-a-bronze", "origen-a-auditoria", "apagar", "bronze-a-silver", "revisar-silver", "silver-a-gold",
        "conciliacion", "borrar-copia"]
EXCEL = ["bronze-a-silver", "revisar-silver", "silver-a-gold"]
CSV = "bronze/excel_csv/cosecha/fecha_carga=2027-01-04/a.csv"
TEMPORAL, DE_DATOS = "java.net.ConnectException: Connection refused", "RuntimeError: No cuadra: ['clientes'] Cliente Demo 07"

SOBRE_EL_LIMITE = "RuntimeError: Cuarentena sobre el limite de 10 %: excel_cosecha/Cliente Demo 07.csv: 3 de 20 filas (15.0 %)"


@pytest.fixture
def m(monkeypatch):
    return Mundo(monkeypatch)


# ---------- orden ----------
def test_corrida_de_la_base_en_orden_y_sin_correos(m):
    m.pedir("base")
    (corrida,) = m.correr_todo()
    assert m.pasos == BASE and m.corridas[corrida]["estado"] == "SUCCEEDED"
    assert m.estado_base() == "stopped" and m.correos == []
    assert not [c for c in m.objetos if c.startswith("auditoria/origen/")]
    assert "auditoria/floricola_auditoria.db/resumen/a.parquet" in m.objetos       # el informe no se borra


def test_silver_no_arranca_hasta_que_la_base_esta_apagada(m):
    m.durante["bronze-a-silver"] = lambda: visto.append(m.estado_base())
    visto = []
    m.pedir("base")
    m.correr_todo()
    assert visto == ["stopped"]


def test_corrida_de_excel_no_toca_la_base(m):
    m.poner(CSV)
    m.correr_todo()
    assert m.pasos == EXCEL and m.correos == [] and m.base == "stopped"


def test_base_ya_encendida_se_usa_y_se_apaga(m):
    m.base = "available"
    m.pedir("base")
    m.correr_todo()
    assert m.pasos == BASE[1:] and m.estado_base() == "stopped"


# ---------- fallos ----------
@pytest.mark.parametrize("paso", ["cdc-a-bronze", "origen-a-auditoria", "bronze-a-silver", "silver-a-gold", "conciliacion"])
def test_fallo_de_datos_no_se_reintenta_apaga_la_base_y_avisa(m, paso):
    m.fallos[paso] = [DE_DATOS]
    m.pedir("base")
    (corrida,) = m.correr_todo()
    hasta = BASE[:BASE.index(paso) + 1]
    assert m.pasos == hasta + ([] if "apagar" in hasta else ["apagar"])            # nada despues, salvo apagar
    assert m.estado_base() == "stopped" and m.corridas[corrida]["estado"] == "FAILED"
    ((asunto, texto),) = m.correos
    assert paso in asunto and f"Paso que falló: {paso}" in texto and "no cuadra" in texto
    assert "(hora de Ecuador)" in texto and "/run/jr_1" in texto and corrida in texto
    assert "Demo" not in texto                                                     # el mensaje original no viaja
    assert "auditoria/origen/clientes/a.parquet" in m.objetos                      # la copia queda para investigar


@pytest.mark.parametrize("paso", [p for p in BASE if p != "apagar"])
def test_fallo_temporal_se_reintenta_una_vez(m, paso):
    m.fallos[paso] = ["ThrottlingException: Rate exceeded" if "-a-" not in paso and paso != "conciliacion" else TEMPORAL]
    m.pedir("base")
    m.correr_todo()
    i = BASE.index(paso)
    assert m.pasos == BASE[:i + 1] + BASE[i:] and m.correos == [] and m.estado_base() == "stopped"


def test_dos_fallos_temporales_seguidos_terminan_en_aviso(m):
    m.fallos["cdc-a-bronze"] = [TEMPORAL, TEMPORAL]
    m.pedir("base")
    m.correr_todo()
    assert m.pasos == ["encender", "cdc-a-bronze", "cdc-a-bronze", "apagar"] and m.estado_base() == "stopped"
    assert len(m.correos) == 1 and "Se reintentó una vez y volvió a fallar" in m.correos[0][1]


def test_cada_paso_tiene_su_propio_reintento(m):
    m.fallos = {"cdc-a-bronze": [TEMPORAL], "silver-a-gold": [TEMPORAL]}
    m.pedir("base")
    m.correr_todo()
    assert m.pasos.count("cdc-a-bronze") == m.pasos.count("silver-a-gold") == 2 and m.correos == []


@pytest.mark.parametrize("mensaje, reintentar", [
    ("RuntimeError: No cuadra: ['facturas']", False),
    (SOBRE_EL_LIMITE + " Connection refused", False),
    ("RuntimeError: Llego sin filas: ['excel_cosecha/a.csv']", False),
    ("RuntimeError: Gold no se escribio: dim_fecha: 1 claves repetidas y 0 vacias", False),
    ("RuntimeError: Conciliacion: 2 diferencias sin explicar. Connection refused", False),     # manda lo de datos
    ("AnalysisException: [UNBOUND_SQL_PARAMETER] Found the unbound parameter: sv_inicio", False),   # fallo real de la fase 2
    ("LAUNCH ERROR | Error downloading from S3 for bucket: x, key: scripts/silver.py", False),      # fallo real de la fase 1
    ("RuntimeError: excel_cosecha: entraron 10 filas y los archivos vigentes tienen 12", True),     # llego un archivo a mitad
    ("org.postgresql.util.PSQLException: The connection attempt failed.", True),
    ("Glue.ConcurrentRunsExceededException", True),
    ("algo que nunca se vio", False),
])
def test_que_se_reintenta(m, mensaje, reintentar):
    causa = json.dumps({"ErrorMessage": mensaje, "JobRunState": "FAILED", "Id": "jr"})
    assert m.f.clasificar("p", {"Error": "States.TaskFailed", "Cause": causa}, "c", [])["reintentar"] is reintentar


def test_los_textos_de_error_del_codigo_son_los_que_busca_la_clasificacion(m):
    """Si alguien cambia un mensaje en glue/, esta prueba avisa."""
    codigo = "".join((RAIZ / "glue" / f).read_text(encoding="utf-8") for f in ("silver.py", "gold.py", "conciliacion.py", "origen_a_auditoria.py"))
    for texto in ("No cuadra", "Cuarentena sobre el limite", "Llego sin filas", "Limite de cuarentena", "Gold no se escribio", "diferencias sin explicar", "bronze no tiene las mismas columnas",
                  "La lista de paises", "San Valentin:", "mes-dia", "no es de solo lectura", "filas y los archivos vigentes tienen"):
        assert texto in codigo, texto


def test_si_tambien_falla_la_clasificacion_la_base_se_apaga_y_hay_correo(m):
    m.fallos = {"cdc-a-bronze": [DE_DATOS], "clasificar": ["Lambda.Unknown"]}
    m.pedir("base")
    m.correr_todo()
    assert m.pasos == ["encender", "cdc-a-bronze", "apagar"] and m.estado_base() == "stopped" and len(m.correos) == 1


# ---------- apagado ----------
def test_apagar_insiste_aunque_aws_rechace_el_pedido(m):
    m.fallos = {"apagar": ["Rds.InternalFailure"] * 5, "consultar": []}
    m.pedir("base")
    m.correr_todo()
    assert m.pasos.count("apagar") == 6 and m.estado_base() == "stopped" and m.correos == []


def test_si_la_base_no_se_apaga_avisa_y_no_sigue(m):
    m.apaga = False
    m.pedir("base")
    m.correr_todo()
    assert "bronze-a-silver" not in m.pasos
    assert len(m.correos) == 1 and "PUEDE SEGUIR ENCENDIDA" in m.correos[0][1]


def test_si_la_base_no_enciende_se_detiene_y_no_corre_nada(m):
    m.enciende = False
    m.pedir("base")
    m.correr_todo()
    assert m.pasos == ["encender"] and len(m.correos) == 1


def test_no_poder_consultar_la_base_tiene_limite(m):
    m.fallos["consultar"] = ["Rds.InternalFailure"] * 500
    m.pedir("base")
    m.correr_todo()
    assert len(m.correos) == 1 and "PUEDE SEGUIR ENCENDIDA" in m.correos[0][1]


# ---------- una sola corrida y ningun Excel perdido ----------
def test_siete_excel_juntos_dan_una_sola_corrida(m):
    for n in range(7):
        m.poner(f"bronze/excel_csv/cosecha/fecha_carga=2027-01-04/{n}.csv")
        m.esperar(10)
    assert len(m.correr_todo()) == 1 and m.pasos == EXCEL


def test_un_excel_a_mitad_de_la_corrida_da_otra_al_terminar(m):
    m.poner(CSV)
    m.durante["silver-a-gold"] = lambda: m.poner(CSV.replace("a.csv", "b.csv"))
    assert len(m.correr_todo()) == 2 and m.pasos == EXCEL * 2


def test_un_excel_antes_de_silver_no_repite_la_corrida_de_la_base(m):
    m.durante["cdc-a-bronze"] = lambda: m.poner(CSV)
    m.pedir("base")
    assert len(m.correr_todo()) == 1


def test_si_la_base_falla_antes_de_silver_el_excel_que_llego_se_procesa(m):
    m.durante["cdc-a-bronze"] = lambda: m.poner(CSV)
    m.fallos["cdc-a-bronze"] = [DE_DATOS]
    m.pedir("base")
    corridas = m.correr_todo()
    assert [c.split("-")[0] for c in corridas] == ["base", "excel"] and m.pasos[-3:] == EXCEL


def test_una_corrida_de_excel_que_falla_antes_de_silver_no_se_repite_sin_fin(m):
    m.fallos["bronze-a-silver"] = ["API:Glue.AccessDeniedException"] * 9
    m.poner(CSV)
    assert len(m.correr_todo()) == 1 and len(m.correos) == 1
    m.esperar(3600)
    m.barrido()
    assert len(m.corridas) == 1


def test_si_aws_rechaza_el_arranque_el_excel_se_procesa_despues(m):
    """El turno queda a nombre de una corrida que no existe: eso no es haberlo intentado."""
    m.rechazos_de_arranque = 1
    with pytest.raises(Exception, match="ThrottlingException"):
        m.poner(CSV)
    assert not m.corridas and m.f.leer_turno()["corrida"].startswith("excel-")
    assert "en curso" in m.barrido()                       # un minuto de margen, por si la corrida aun no figura
    m.esperar(3600)
    m.barrido()
    assert len(m.correr_todo()) == 1 and m.pasos == EXCEL and m.correos == []


def test_si_aws_rechaza_el_arranque_manual_el_pedido_sigue_anotado(m):
    m.rechazos_de_arranque = 1
    with pytest.raises(Exception, match="ThrottlingException"):
        m.pedir("base")
    m.esperar(3600)
    m.barrido()
    m.correr_todo()
    assert m.pasos == BASE


def test_un_aviso_repetido_no_lanza_nada(m):
    m.poner(CSV)
    m.correr_todo()
    aviso = {"Records": [{"s3": {"object": {"key": CSV.replace("=", "%3D")}}}]}
    assert m.f.lambda_handler(aviso, None) == "No hay nada pendiente."


@pytest.mark.parametrize("origen, pasos", [("base", BASE), ("excel", EXCEL)])
def test_un_pedido_durante_otra_corrida_espera_su_turno(m, origen, pasos):
    m.poner(CSV)
    assert "arranca cuando termine" in m.pedir(origen)
    assert len(m.correr_todo()) == 2 and m.pasos == EXCEL + pasos
    assert not [c for c in m.objetos if "pedido_" in c]


def test_si_dos_llamadas_compiten_solo_una_toma_el_turno(m):
    for turno in (None, "leer"):
        turno = turno and m.f.leer_turno()
        assert [m.f.tomar_turno("x", turno), m.f.tomar_turno("y", turno)] == [True, False]


def test_una_corrida_sin_turno_no_toca_nada(m):
    m.poner(CSV)                        # hay otra en curso, con el turno
    m.base = "available"
    estado, error, _, _ = ejecutar(DEFINICION, {"origen": "base"}, "a-mano", m.tarea, m.esperar)
    assert (estado, error) == ("FAILED", "turno") and m.pasos == [] and m.base == "available"


# ---------- barrido: la base que se enciende sola ----------
def test_el_barrido_apaga_la_base_que_se_encendio_sola_y_avisa(m):
    m.base, m.cambio = "starting", (m.ahora + dt.timedelta(minutes=5), "available")
    m.barrido()
    m.correr_todo()
    assert m.pasos == ["apagar", "avisar-apagado"] and m.estado_base() == "stopped"
    assert len(m.correos) == 1 and "Ya está apagada" in m.correos[0][1]


def test_el_barrido_no_interrumpe_una_corrida(m):
    m.durante["cdc-a-bronze"] = lambda: respuestas.append(m.barrido())
    respuestas = []
    m.pedir("base")
    m.correr_todo()
    assert "en curso" in respuestas[0] and m.pasos == BASE


def test_el_barrido_no_hace_nada_si_todo_esta_en_orden(m):
    assert m.barrido() == "No hay nada pendiente." and not m.corridas and not m.correos


def test_el_barrido_recupera_un_excel_cuyo_aviso_se_perdio(m):
    m.poner(CSV, avisar=False)
    m.barrido()
    m.correr_todo()
    assert m.pasos == EXCEL


# ---------- correos ----------
POR_MOTIVO = [("excel_cosecha", "fecha_ilegible, tallos_no_valido", 2), ("facturas", "sin_padre_clientes", 1)]


@pytest.mark.parametrize("cuarentena, sin_pais, en_el_correo", [
    (POR_MOTIVO, 0, ["3 filas en cuarentena", "excel_cosecha: 2 por fecha_ilegible, tallos_no_valido", "facturas: 1 por sin_padre_clientes"]),
    ([], 2, ["2 clientes con país por revisar"])])
def test_cuarentena_y_paises_avisan_y_el_proceso_sigue(m, cuarentena, sin_pais, en_el_correo):
    m.cuarentena, m.sin_pais = cuarentena, sin_pais
    m.poner(CSV)
    m.correr_todo()
    assert m.pasos == EXCEL and len(m.correos) == 1 and all(x in m.correos[0][1] for x in en_el_correo)


@pytest.mark.parametrize("athena", ["SUCCEEDED", "FAILED"])
def test_sobre_el_limite_se_detiene_sin_reintentar_y_dice_cuantas_por_tabla_y_motivo(m, athena):
    m.cuarentena, m.athena, m.fallos["bronze-a-silver"] = POR_MOTIVO, athena, [SOBRE_EL_LIMITE]
    m.poner(CSV)
    m.correr_todo()
    assert m.pasos == ["bronze-a-silver"]                                          # ni reintento ni gold
    ((_, texto),) = m.correos
    assert "demasiadas filas en cuarentena" in texto and "Demo" not in texto
    assert ("excel_cosecha: 2 por fecha_ilegible" if athena == "SUCCEEDED" else "El detalle está en Athena") in texto
    m.esperar(3600)
    assert m.barrido() == "No hay nada pendiente."                                 # no insiste cada hora con el mismo archivo


def test_una_lista_larga_de_motivos_se_recorta(m):
    texto = m.f.por_tabla_y_motivo([("t", f"m{n}", 1) for n in range(35)])
    assert texto.count("\n") == 30 and texto.endswith("y 5 motivos más")


def test_excel_rechazado_avisa_sin_nombre_de_archivo_y_no_lanza_corrida(m):
    m.poner("cuarentena/excel/mermas/fecha_carga=2027-01-04/Cliente Demo 07.xlsx")
    ((asunto, texto),) = m.correos
    assert asunto == "Floricola: Excel rechazado" and "mermas" in texto and "Demo" not in texto and not m.corridas


@pytest.mark.parametrize("estado, motivo", [("ABORTED", "a mano"), ("TIMED_OUT", "4 horas")])
def test_una_corrida_detenida_tambien_avisa_y_luego_se_apaga_la_base(m, estado, motivo):
    m.pedir("base")
    (corrida,) = m.corridas
    m.base = "available"
    m.terminar(corrida, estado)
    assert len(m.correos) == 1 and motivo in m.correos[0][1]
    m.barrido()
    m.correr_todo()
    assert m.estado_base() == "stopped" and len(m.correos) == 2


# ---------- la definicion ----------
def test_todo_paso_con_servicio_atrapa_sus_fallos_y_glue_espera_el_final():
    tareas = [e for e in DEFINICION["States"].values() if e["Type"] == "Task"]
    assert all(e["Catch"][0]["ErrorEquals"] == ["States.ALL"] for e in tareas)
    assert {e["Resource"] for e in tareas if ":glue:" in e["Resource"]} == {"arn:aws:states:::glue:startJobRun.sync"}
