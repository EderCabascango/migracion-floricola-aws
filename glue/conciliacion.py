"""Conciliacion, paso 2: compara origen, bronze, silver y gold, y explica cada diferencia.

Escribe dos tablas, resumen y detalle, y despues falla si queda una diferencia sin explicar.
Una diferencia solo esta explicada si aparece, con su motivo, en config/conciliacion.json.
Argumentos: --base <ruta del lake>   --config <conciliacion.json>
"""
import json
import re
import sys
from decimal import Decimal
from functools import reduce
from pyspark.errors import AnalysisException
from pyspark.sql import SparkSession, functions as F, Window

def argumento(nombre, por_defecto):
    return sys.argv[sys.argv.index(nombre) + 1] if nombre in sys.argv else por_defecto

BASE = argumento("--base", "s3://fuyu-floricola-lake-wladi")
RUTA_CONFIG = argumento("--config", f"{BASE}/config/conciliacion.json")
CATALOGO_LOCAL = argumento("--catalogo", "")   # solo en pruebas: carpeta de un catalogo Iceberg local
BRONZE = f"{BASE}/bronze"

b = SparkSession.builder
if CATALOGO_LOCAL:
    b = (b.config("spark.sql.catalog.lake", "org.apache.iceberg.spark.SparkCatalog")
          .config("spark.sql.catalog.lake.type", "hadoop").config("spark.sql.catalog.lake.warehouse", CATALOGO_LOCAL))
else:
    b = (b.config("spark.sql.extensions", "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
          .config("spark.sql.catalog.lake", "org.apache.iceberg.spark.SparkCatalog")
          .config("spark.sql.catalog.lake.catalog-impl", "org.apache.iceberg.aws.glue.GlueCatalog")
          .config("spark.sql.catalog.lake.io-impl", "org.apache.iceberg.aws.s3.S3FileIO")
          .config("spark.sql.catalog.lake.warehouse", f"{BASE}/auditoria/"))
spark = b.getOrCreate()
spark.catalog.clearCache()

CONFIG = json.loads(spark.read.text(RUTA_CONFIG, wholetext=True).first()[0])

# Nombres de las cinco comparaciones
A, B, C, D, E = ("a. origen y bronze", "b. cambios del CDC", "c. bronze y silver", "d. silver y gold", "e. Excel y ERP")
INFORMATIVAS = {E}                                  # se muestran, pero no hacen fallar el job

# ================= 1. Diferencias esperadas =================
# (tabla, tipo, columna, valor en origen, valor en destino, motivo). En "falta", el valor en origen es la clave.
APUNTAN_A = {"clientes": {"pedidos": "cliente_id", "facturas": "cliente_id"},
             "variedades": {t: "variedad_id" for t in ("productos", "recepcion_lineas", "lotes", "pedido_lineas", "factura_lineas")}}
esperadas = []
REPETIDOS = {}      # tabla: ID que no deben quedar en silver
DEBEN_CAMBIAR = {}  # (tabla, columna): valores que silver tiene que haber cambiado
for tabla, regla in CONFIG["unificados"].items():
    REPETIDOS[tabla] = [p["repetido"] for p in regla["pares"]]
    for p in regla["pares"]:
        esperadas.append((tabla, "falta", "", p["repetido"], "", f"{regla['motivo']}: {p['nombre']}"))
        for hija, columna in APUNTAN_A[tabla].items():
            esperadas.append((hija, "distinto", columna, p["repetido"], p["principal"], f"{regla['motivo_id']}: {p['nombre']}"))
            DEBEN_CAMBIAR[(hija, columna)] = REPETIDOS[tabla]
for escrito, oficial in CONFIG["paises"]["cambios"].items():
    esperadas.append(("clientes", "distinto", "pais", escrito, oficial, CONFIG["paises"]["motivo"]))
DEBEN_CAMBIAR[("clientes", "pais")] = list(CONFIG["paises"]["cambios"])
esperadas = F.broadcast(spark.createDataFrame(
    esperadas, "tabla string, tipo string, columna string, origen string, destino string, motivo string"))

# ================= 2. Comparador =================
RESUMEN, DETALLES = [], []   # filas del resumen; DataFrames del detalle
COLUMNAS_DETALLE = ["comparacion", "tabla", "clave", "tipo", "columna", "origen", "destino", "motivo"]
SIN_DIFERENCIA = "Sin diferencia"
POR_COMPARAR = []            # (comparacion, tabla, origen, destino, clave, columnas, sumas, distintos)

def anotar(comp, tabla, medida, origen, destino, explicada=False, motivo="Sin explicar"):
    diferencia = destino - origen
    if diferencia == 0:
        explicada, motivo = True, SIN_DIFERENCIA
    RESUMEN.append((comp, tabla, medida, str(origen), str(destino), str(diferencia), "sí" if explicada else "no", motivo,
                    comp in INFORMATIVAS))

def agrupar(motivos):
    """'motivo: caso' de muchos casos -> 'motivo (n casos)', para que el resumen se lea en una linea."""
    grupos = {}
    for m in motivos:
        grupos.setdefault(m.split(":")[0], []).append(m)
    return "; ".join(f"{g} ({len(v)} casos)" if len(v) > 1 else g for g, v in grupos.items())

def guardar_detalle(det):
    DETALLES.append(det.select(*COLUMNAS_DETALLE).localCheckpoint())
    return DETALLES[-1]

def comparar(comp, tabla, o, d, clave, columnas, sumas=(), distintos=()):
    """Anota dos tablas para compararlas fila por fila; el trabajo se hace una sola vez, en comparar_todo."""
    POR_COMPARAR.append((comp, tabla, o, d, clave, columnas, sumas, distintos))

def comparar_todo():
    """Todas las tablas en un solo cruce: cada fila pasa a (comparacion, tabla, clave, {columna: valor como texto}).
    Como todo se compara como texto, un centavo o un espacio de mas ya es una diferencia."""
    ES = ["comparacion", "tabla"]
    def juntar(lado):
        partes = []
        for comp, tabla, o, d, clave, columnas, *_ in POR_COMPARAR:
            valores = F.map_from_arrays(F.array(*[F.lit(c) for c in columnas]), F.array(*[F.col(c).cast("string") for c in columnas]))
            partes.append((o, d)[lado].select(F.lit(comp).alias("comparacion"), F.lit(tabla).alias("tabla"),
                                              F.col(clave).cast("string").alias("clave"), valores.alias("v")))
        return reduce(lambda a, x: a.unionByName(x), partes).localCheckpoint()   # corta el historial: planes cortos, job rapido
    lados = [juntar(0), juntar(1)]

    # totales de cada lado
    filas, columnas_de = [], []
    for df in lados:
        filas.append({(r["comparacion"], r["tabla"]): r for r in df.groupBy(*ES).agg(F.count(F.lit(1)).alias("filas"), F.countDistinct("clave").alias("claves")).collect()})
        columnas_de.append({(r["comparacion"], r["tabla"], r["key"]): r for r in df.select(*ES, F.explode("v")).groupBy(*ES, "key").agg(
            F.sum(F.expr("try_cast(value as decimal(18,4))")).alias("suma"), F.countDistinct("value").alias("distintos")).collect()})

    # diferencias
    unico = lambda df, v: df.dropDuplicates(ES + ["clave"]).withColumnRenamed("v", v)
    j = unico(lados[0], "o").join(unico(lados[1], "d"), ES + ["clave"], "full_outer").localCheckpoint()
    texto = lambda x: F.lit(x).cast("string")
    forma = lambda df, tipo, columna, x, y: df.select(*ES, "clave", F.lit(tipo).alias("tipo"), columna.alias("columna"), x.alias("origen"), y.alias("destino"))
    celdas = (j.where("o is not null and d is not null").select(*ES, "clave", "d", F.explode("o").alias("columna", "origen"))
              .withColumn("destino", F.col("d")[F.col("columna")]))
    partes = [forma(j.where("d is null"), "falta", texto(""), F.col("clave"), texto(None)),
              forma(j.where("o is null"), "sobra", texto(""), texto(None), F.col("clave")),
              forma(celdas.where("not (origen <=> destino)"), "distinto", F.col("columna"), F.col("origen"), F.col("destino"))]
    for df, es_origen in zip(lados, (True, False)):
        n = df.groupBy(*ES, "clave").count().where("count > 1 or clave is null").withColumn("count", F.col("count").cast("string"))
        partes.append(forma(n, "repetida", texto(""), *((F.col("count"), texto(None)) if es_origen else (texto(None), F.col("count")))))
    # estaba previsto que silver lo cambiara y quedo igual
    prohibidos = F.broadcast(spark.createDataFrame([(C, t, c, x) for (t, c), xs in DEBEN_CAMBIAR.items() for x in xs] + [(C, t, "", x) for t, xs in REPETIDOS.items() for x in xs],
                                                   "comparacion string, tabla string, columna string, origen string"))
    partes.append(forma(celdas.where("origen <=> destino").join(prohibidos, ES + ["columna", "origen"], "left_semi"),
                        "sin_cambiar", F.col("columna"), F.col("origen"), F.col("destino")))
    partes.append(forma(lados[1].withColumn("columna", texto("")).withColumn("origen", F.col("clave")).join(prohibidos, ES + ["columna", "origen"], "left_semi"),
                        "sin_unificar", texto(""), F.col("clave"), F.col("clave")))
    det = reduce(lambda a, x: a.unionByName(x), partes).alias("t")
    det = det.join(esperadas.alias("e"), (F.col("t.comparacion") == C) & (F.col("t.tabla") == F.col("e.tabla")) & (F.col("t.tipo") == F.col("e.tipo"))
                   & (F.col("t.columna") == F.col("e.columna")) & (F.col("t.origen") == F.col("e.origen"))
                   & (F.coalesce("t.destino", F.lit("")) == F.col("e.destino")), "left").select("t.*", "e.motivo")
    det = guardar_detalle(det)
    cuentas = {}
    for r in det.groupBy(*ES, "tipo").agg(F.count(F.lit(1)).alias("n"), F.countDistinct("clave").alias("claves"),
                                         F.count(F.when(F.col("motivo").isNull(), 1)).alias("sin"), F.sort_array(F.collect_set("motivo")).alias("motivos")).collect():
        cuentas.setdefault((r["comparacion"], r["tabla"]), {})[r["tipo"]] = r

    # resumen
    for comp, tabla, _o, _d, _k, _c, sumas, distintos in POR_COMPARAR:
        cuenta, vacia = cuentas.get((comp, tabla), {}), {"filas": 0, "claves": 0}
        fo, fd = (filas[x].get((comp, tabla), vacia) for x in (0, 1))
        n = lambda t: cuenta[t]["claves"] if t in cuenta else 0
        def medida(nombre, origen, destino, *tipos):
            pendientes = sum(cuenta[t]["sin"] for t in tipos if t in cuenta)
            anotar(comp, tabla, nombre, origen, destino, not pendientes, f"Sin explicar: {pendientes}. Ver detalle" if pendientes
                   else agrupar(m for t in tipos if t in cuenta for m in cuenta[t]["motivos"]))
        medida("filas", fo["filas"], fd["filas"], "falta", "sobra", "repetida")
        medida("claves del origen que están en el destino", fo["claves"], fo["claves"] - n("falta"), "falta")
        medida("claves del destino que están en el origen", fd["claves"], fd["claves"] - n("sobra"), "sobra")
        en_ambos = fo["claves"] - n("falta")
        medida("filas iguales en todas las columnas", en_ambos, en_ambos - n("distinto"), "distinto")
        for t, nombre in (("repetida", "claves repetidas o vacías"), ("sin_unificar", "registros previstos sin unificar"),
                          ("sin_cambiar", "valores previstos sin cambiar")):
            if t in cuenta:
                medida(nombre, 0, cuenta[t]["n"], t)
        de = lambda x, c, que: (columnas_de[x].get((comp, tabla, c)) or {que: None})[que] or 0
        for c in sumas:
            anotar(comp, tabla, f"suma de {c}", Decimal(de(0, c, "suma")), Decimal(de(1, c, "suma")))
        for c in distintos:
            anotar(comp, tabla, f"{c} distintos", de(0, c, "distintos"), de(1, c, "distintos"))
    return det

# ================= 3. Lectura de cada capa =================
def marca_de(fecha):
    """Ultimo seq del CDC que ya estaba dentro de la foto; sin marca vale 0 (se aplica todo)."""
    try:
        marcas = spark.read.parquet(f"{BRONZE}/erp/_marca/").where(F.col("fecha_carga") == fecha)
    except AnalysisException:
        return 0
    return marcas.first()["seq_desde"] if marcas.count() else 0

cdc = spark.read.parquet(f"{BRONZE}/cdc/").select("seq", "tabla", "operacion", "fila_id", "datos").localCheckpoint()

def estado_en_bronze(tabla):
    """Ultima foto, con los cambios del CDC posteriores a su marca."""
    foto = spark.read.parquet(f"{BRONZE}/erp/{tabla}/")
    ultima = foto.agg(F.max("fecha_carga")).first()[0]
    foto = foto.where(F.col("fecha_carga") == ultima).drop("fecha_carga")
    ultimo = Window.partitionBy("fila_id").orderBy(F.col("seq").desc())
    cambio = (cdc.where((F.col("tabla") == tabla) & (F.col("seq") > marca_de(ultima)))
              .withColumn("n", F.row_number().over(ultimo)).where("n = 1"))
    vivos = cambio.where("operacion <> 'DELETE'").select(F.from_json("datos", foto.schema).alias("d")).select("d.*")
    return foto.join(cambio.select(F.col("fila_id").alias("id")), "id", "left_anti").unionByName(vivos)

origen = lambda t: spark.read.parquet(f"{BASE}/auditoria/origen/{t}").drop("_leido_en")
silver = lambda t: spark.table(f"lake.floricola_silver.{t}")
gold = lambda t: spark.table(f"lake.floricola_gold.{t}")

SUMAS = {   # tallos y dinero de cada tabla
    "recepcion_lineas": ["tallos_totales", "tallos_exportacion", "tallos_nacional"], "lotes": ["tallos_iniciales"],
    "recepcion_devoluciones": ["tallos"], "pedido_lineas": ["bonches", "precio_tallo"],
    "facturas": ["subtotal", "iva", "total"], "factura_lineas": ["cantidad", "base", "iva"],
}
TABLAS = ["variedades", "productos", "clientes", "motivos_devolucion", "cultivos", "recepciones", "recepcion_lineas", "lotes",
          "recepcion_devoluciones", "pedidos", "pedido_lineas", "facturas", "factura_lineas"]

leido = spark.read.parquet(f"{BASE}/auditoria/origen/cambios", f"{BASE}/auditoria/origen/clientes").agg(F.min("_leido_en")).first()[0]
print(f"Copia de la base usada como origen: {leido} (UTC en AWS)")

# ================= 4. a) origen y bronze   c) bronze y silver =================
for t in TABLAS:
    fuente, en_bronze = origen(t), estado_en_bronze(t)
    columnas = [c for c in fuente.columns if c != "id"]
    if set(columnas) != set(en_bronze.columns) - {"id"}:
        raise RuntimeError(f"{t}: bronze no tiene las mismas columnas que el origen")
    comparar(A, t, fuente, en_bronze, "id", columnas, SUMAS.get(t, []))
    if t == "clientes":                             # silver guarda ademas el pais tal como llego
        en_bronze, columnas = en_bronze.withColumn("pais_original", F.col("pais")), columnas + ["pais_original"]
    comparar(C, t, en_bronze, silver(t), "id", columnas, SUMAS.get(t, []))

# ================= 5. b) cambios del CDC =================
comparar(B, "cambios", origen("cambios"), cdc, "seq", ["tabla", "operacion", "fila_id", "datos"])
# ================= 6. c) Excel: de bronze a silver no tienen clave, se comparan filas y sumas =================
def excel_en_bronze(tipo):
    vigentes = {}   # archivo: (fecha de carga, ruta); vale la carga mas reciente de cada archivo
    for (ruta,) in spark.read.format("binaryFile").load(f"{BRONZE}/excel_csv/{tipo}/*/*.csv").select("path").collect():
        carga, archivo = re.search(r"fecha_carga=(\d{4}-\d{2}-\d{2})/", ruta), ruta.rsplit("/", 1)[1]
        vigentes[archivo] = max(vigentes.get(archivo, ("", "")), (carga.group(1) if carga else "", ruta))
    df = spark.read.option("header", True).csv([ruta for _, ruta in vigentes.values()])
    return df.toDF(*[c.lower().replace(" ", "_") for c in df.columns])

for tipo, columna in (("cosecha", "tallos"), ("mermas", "tallos"), ("precios", "precio_por_tallo")):
    medir = lambda df: df.agg(F.count(F.lit(1)), F.coalesce(F.sum(F.expr(f"try_cast({columna} as decimal(18,4))")), F.lit(0).cast("decimal(18,4)"))).first()
    (filas_b, suma_b), (filas_s, suma_s) = medir(excel_en_bronze(tipo)), medir(silver(f"excel_{tipo}"))
    anotar(C, f"excel_{tipo}", "filas", filas_b, filas_s)
    anotar(C, f"excel_{tipo}", f"suma de {columna}", suma_b, suma_s)

# ================= 7. d) silver y gold, sin usar los SQL de gold =================
renombrar = lambda df, **n: df.select(*[F.col(viejo).alias(nuevo) for nuevo, viejo in n.items()])
facturas, recepciones = silver("facturas"), silver("recepciones").where("estado <> 'anulada'")
lineas = renombrar(silver("factura_lineas").alias("l").join(facturas.alias("f"), F.col("l.factura_id") == F.col("f.id"), "left"),
                   factura_linea_id="l.id", factura_id="l.factura_id", numero_factura="f.numero", fecha="f.fecha", cliente_id="f.cliente_id",
                   variedad_id="l.variedad_id", largo_cm="l.largo_cm", tallos="l.cantidad", precio_tallo="l.precio_unitario", monto="l.base", estado="f.estado")
cosecha = silver("recepcion_lineas").alias("l").join(recepciones.alias("r"), F.col("l.recepcion_id") == F.col("r.id"))
rechazo = silver("recepcion_devoluciones").alias("d").join(cosecha.select(F.col("l.id").alias("linea"), "l.variedad_id", "r.fecha", "r.cultivo_id"), F.col("d.linea_id") == F.col("linea"))
rechazo = rechazo.select(F.col("d.id").alias("devolucion_id"), "fecha", F.col("cultivo_id").alias("finca_id"), "variedad_id", "motivo_id", "tallos")
cosecha = renombrar(cosecha, recepcion_linea_id="l.id", fecha="r.fecha", finca_id="r.cultivo_id", variedad_id="l.variedad_id", largo_cm="l.largo_cm",
                    tallos_totales="l.tallos_totales", tallos_exportables="l.tallos_exportacion", tallos_rechazados="l.tallos_nacional")
pedidos = renombrar(silver("pedidos"), pedido_id="id", numero_pedido="numero", cliente_id="cliente_id", fecha_pedido="fecha_pedido",
                    fecha_despacho="fecha_despacho", estado="estado")
ESPERADO_EN_GOLD = {   # tabla de gold: (lo que debe tener segun silver, clave, sumas, conteos de valores distintos)
    "dim_cliente": (renombrar(silver("clientes"), cliente_id="id", nombre="nombre", pais="pais", pais_original="pais_original"), "cliente_id", [], []),
    "dim_variedad": (renombrar(silver("variedades"), variedad_id="id", nombre="nombre"), "variedad_id", [], []),
    "dim_finca": (renombrar(silver("cultivos"), finca_id="id", codigo="codigo", nombre="nombre", es_propia="es_propio"), "finca_id", [], []),
    "dim_motivo": (renombrar(silver("motivos_devolucion"), motivo_id="id", nombre="nombre"), "motivo_id", [], []),
    "fact_ventas": (lineas.where("estado = 'emitida'").drop("estado"), "factura_linea_id", ["tallos", "monto"], ["factura_id"]),
    "fact_anuladas": (lineas.where("estado = 'anulada'").drop("estado"), "factura_linea_id", ["tallos", "monto"], ["factura_id"]),
    "fact_cosecha": (cosecha, "recepcion_linea_id", ["tallos_totales", "tallos_exportables", "tallos_rechazados"], []),
    "fact_rechazo": (rechazo, "devolucion_id", ["tallos"], []),
    "fact_pedidos": (pedidos, "pedido_id", [], []),
}
for t, (esperado, clave, sumas, distintos) in ESPERADO_EN_GOLD.items():
    comparar(D, t, esperado, gold(t), clave, [c for c in esperado.columns if c != clave], sumas, distintos)

detalle_tablas = comparar_todo()
# un cambio que falta en bronze se perdio, o todavia no se ha cargado
ultimo = cdc.agg(F.coalesce(F.max("seq"), F.lit(0))).first()[0]
faltan = [int(x["clave"]) for x in detalle_tablas.where((F.col("comparacion") == B) & (F.col("tipo") == "falta")).select("clave").collect()]
perdidos, sin_cargar = sum(x < ultimo for x in faltan), sum(x > ultimo for x in faltan)
if perdidos:
    print(f"AVISO: {perdidos} cambios con seq menor que el ultimo cargado no estan en bronze: se perdieron (confirmados tarde)")
if sin_cargar:
    print(f"AVISO: {sin_cargar} cambios posteriores al ultimo cargado: falta correr cdc-a-bronze")

# ================= 8. e) Excel y ERP (informativo) =================
fincas = silver("cultivos").select(F.col("id").alias("cultivo_id"), F.col("nombre").alias("finca"))
motivos = silver("motivos_devolucion").select(F.col("id").alias("motivo_id"), F.col("nombre").alias("motivo_rechazo"))
base_erp = silver("recepcion_lineas").alias("l").join(recepciones.alias("r"), F.col("l.recepcion_id") == F.col("r.id")).join(fincas, "cultivo_id")
erp = {"cosecha": base_erp.select("fecha", "finca", "variedad_id", "largo_cm", F.col("tallos_totales").alias("tallos")),
       "mermas": silver("recepcion_devoluciones").alias("d").join(base_erp.select(F.col("l.id").alias("linea_id"), "fecha", "finca", "variedad_id"), "linea_id")
                 .join(motivos, "motivo_id").select("fecha", "finca", "variedad_id", "motivo_rechazo", "tallos")}
excel = {"cosecha": silver("excel_cosecha").withColumnRenamed("largo", "largo_cm"),
         "mermas": silver("excel_mermas").withColumnRenamed("motivo", "motivo_rechazo")}
nombres = silver("variedades").select(F.col("id").alias("variedad_id"), F.col("nombre").alias("variedad"))
# El Excel de mermas no trae el largo: se compara por motivo
for t, grupo in (("cosecha", ["fecha", "finca", "variedad_id", "largo_cm"]), ("mermas", ["fecha", "finca", "variedad_id", "motivo_rechazo"])):
    # copias de mas: de n filas identicas del Excel, n - 1 no tienen por que estar en el ERP
    copias = (excel[t].where("posible_duplicado").groupBy(*grupo, "variedad_escrita", "tallos").count()
              .groupBy(*grupo).agg(F.sum(F.col("count") - 1).alias("copias"), F.sum((F.col("count") - 1) * F.col("tallos")).alias("tallos_copias")))
    sumar = lambda df, p: df.groupBy(*grupo).agg(F.count(F.lit(1)).alias(f"filas_{p}"), F.sum("tallos").alias(f"tallos_{p}"))
    j = (sumar(excel[t], "excel").join(sumar(erp[t], "erp"), grupo, "full_outer").join(copias, grupo, "left").join(nombres, "variedad_id", "left")
         .fillna(0, ["filas_excel", "tallos_excel", "filas_erp", "tallos_erp", "copias", "tallos_copias"]).cache())
    repetidas = (F.col("filas_excel") - F.col("copias") == F.col("filas_erp")) & (F.col("tallos_excel") - F.col("tallos_copias") == F.col("tallos_erp"))
    tot = j.agg(*[F.sum(c).alias(c) for c in ("filas_excel", "filas_erp", "tallos_excel", "tallos_erp")],
                F.count(F.lit(1)).alias("grupos"),
                F.count(F.when((F.col("filas_excel") == F.col("filas_erp")) & (F.col("tallos_excel") == F.col("tallos_erp")), 1)).alias("iguales")).first()
    distintas = j.where("filas_excel <> filas_erp or tallos_excel <> tallos_erp")
    det = guardar_detalle(distintas.select(F.lit(E).alias("comparacion"),
        F.lit(t).alias("tabla"), F.concat_ws(" | ", "fecha", "finca", "variedad", grupo[3]).alias("clave"),
        F.when(F.col("filas_erp") == 0, "sobra").when(F.col("filas_excel") == 0, "falta").otherwise("distinto").alias("tipo"),
        F.lit("filas y tallos").alias("columna"),
        F.concat_ws(" / ", "filas_excel", "tallos_excel").alias("origen"), F.concat_ws(" / ", "filas_erp", "tallos_erp").alias("destino"),
        F.when(repetidas, F.concat(F.lit("Fila repetida en el Excel: "), F.col("copias"), F.lit(" de más"))).alias("motivo")))
    pendientes = det.where("motivo is null").count()
    motivo = CONFIG["excel"]["motivo"] if not pendientes else f"Sin explicar: {pendientes} grupos. Ver detalle"
    for medida, x, y in (("filas", tot["filas_excel"], tot["filas_erp"]), ("suma de tallos", tot["tallos_excel"], tot["tallos_erp"]),
                         ("grupos iguales", tot["grupos"], tot["iguales"])):
        anotar(E, t, medida, x, y, not pendientes, motivo)

# ================= 9. Escribir y decidir =================
# Primero se escribe y despues se falla: el informe hace falta sobre todo cuando algo no cuadra
detalle = reduce(lambda x, y: x.unionByName(y), DETALLES).withColumn("explicada", F.when(F.col("motivo").isNull(), "no").otherwise("sí"))
resumen = spark.createDataFrame(RESUMEN, "comparacion string, tabla string, medida string, origen string, destino string, "
                                         "diferencia string, explicada string, motivo string, informativa boolean")
for c in ("origen", "destino", "diferencia"):
    resumen = resumen.withColumn(c, F.col(c).cast("decimal(18,4)"))
spark.sql("create database if not exists lake.floricola_auditoria")
for nombre, df in (("resumen", resumen.coalesce(1)), ("detalle", detalle.coalesce(1))):
    df.withColumn("_procesado_en", F.current_timestamp()).writeTo(f"lake.floricola_auditoria.{nombre}").using("iceberg").createOrReplace()

numero = lambda x: x.removesuffix(".0000")
print(f"{'comparación':<20} {'tabla':<23} {'medida':<43} {'origen':>14} {'destino':>14} {'diferencia':>11}  expl.  motivo")
for comp, tabla, medida, o, d, dif, exp, motivo, _ in sorted(RESUMEN, key=lambda r: r[0]):
    if motivo != SIN_DIFERENCIA:
        print(f"{comp:<20} {tabla:<23} {medida:<43} {numero(o):>14} {numero(d):>14} {numero(dif):>11}  {exp:<5}  {motivo}")
for comp in (A, B, C, D, E):
    suyas = [r for r in RESUMEN if r[0] == comp]
    print(f"{comp}: {len(suyas)} medidas, {sum(r[7] == SIN_DIFERENCIA for r in suyas)} sin diferencia, "
          f"{sum(r[7] != SIN_DIFERENCIA and r[6] == 'sí' for r in suyas)} explicadas, {sum(r[6] == 'no' for r in suyas)} sin explicar")

graves = [r for r in RESUMEN if r[6] == "no" and not r[8]]
if graves:
    raise RuntimeError(f"Conciliacion: {len(graves)} diferencias sin explicar. " + "; ".join(f"{r[0]}, {r[1]}, {r[2]}: {numero(r[5])}" for r in graves[:10]))
print("CONCILIADO: ninguna diferencia sin explicar")
