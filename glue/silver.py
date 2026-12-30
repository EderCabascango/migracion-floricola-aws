"""bronze -> silver: estado actual, unificacion, contrato de datos, cuarentena y control de calidad.

Argumentos: --base <ruta del lake>   --duplicados marcar|apartar (filas identicas del Excel)
            --config <ruta de negocio.json> (por defecto, la del lake)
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
# Dos filas identicas pueden ser una doble digitacion o dos entregas reales: por defecto no se borra nada
DUPLICADOS = argumento("--duplicados", "marcar")
RUTA_CONFIG = argumento("--config", f"{BASE}/config/negocio.json")
BD = "floricola_silver"
CATALOGO_LOCAL = argumento("--catalogo", "")   # solo en pruebas: carpeta de un catalogo Iceberg local
ICEBERG = BASE.startswith("s3://") or bool(CATALOGO_LOCAL)
BRONZE = f"{BASE}/bronze"

b = SparkSession.builder
if CATALOGO_LOCAL:
    b = (b.config("spark.sql.catalog.lake", "org.apache.iceberg.spark.SparkCatalog")
          .config("spark.sql.catalog.lake.type", "hadoop").config("spark.sql.catalog.lake.warehouse", CATALOGO_LOCAL))
elif ICEBERG:
    b = (b.config("spark.sql.extensions", "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
          .config("spark.sql.catalog.lake", "org.apache.iceberg.spark.SparkCatalog")
          .config("spark.sql.catalog.lake.catalog-impl", "org.apache.iceberg.aws.glue.GlueCatalog")
          .config("spark.sql.catalog.lake.io-impl", "org.apache.iceberg.aws.s3.S3FileIO")
          .config("spark.sql.catalog.lake.warehouse", f"{BASE}/silver/"))
spark = b.getOrCreate()
spark.catalog.clearCache()   # si la sesion viene de otra corrida, libera sus tablas en memoria
if ICEBERG:
    spark.sql(f"create database if not exists lake.{BD}")

NEGOCIO = json.loads(spark.read.text(RUTA_CONFIG, wholetext=True).first()[0])   # reglas de negocio
LIMITE = Decimal(str(NEGOCIO["cuarentena"]["limite"]))   # parte de las filas que puede ir a cuarentena; Decimal: 10 % exacto
if not 0 <= LIMITE < 1:
    raise RuntimeError("Limite de cuarentena: debe ser un numero entre 0 y 1")

def escribir(df, nombre):
    if ICEBERG:
        df.writeTo(f"lake.{BD}.{nombre}").using("iceberg").createOrReplace()
    else:
        df.write.mode("overwrite").parquet(f"{BASE}/silver/{nombre}")

# ================= CONTRATO DE DATOS: que debe cumplir cada tabla =================
# los pedidos de inicios de enero de 2024 se tomaron en diciembre de 2023
ENTRE_FECHAS = "{c} between date'2023-12-01' and current_date()"
# tabla: (obligatorias, {columna: tabla_padre}, {nombre_de_regla: condicion que debe ser cierta})
CONTRATO = {   # el orden importa: primero los padres
    "variedades": (["nombre"], {}, {}),
    "clientes":   (["nombre"], {}, {}),   # el pais no se exige: el desconocido queda "Por revisar"
    "cultivos":   (["nombre"], {}, {}),
    "motivos_devolucion": (["nombre"], {}, {}),
    "productos":  (["variedad_id"], {"variedad_id": "variedades"}, {"largo_valido": "largo_cm between 30 and 100"}),
    "recepciones": (["fecha", "cultivo_id"], {"cultivo_id": "cultivos"},
        {"fecha_en_rango": ENTRE_FECHAS.format(c="fecha"), "estado_conocido": "estado in ('cerrada','anulada')"}),
    "recepcion_lineas": (["recepcion_id", "variedad_id"], {"recepcion_id": "recepciones", "variedad_id": "variedades"},
        {"tallos_positivos": "tallos_totales > 0",
         "tallos_cuadran": "coalesce(tallos_exportacion,0) + coalesce(tallos_nacional,0) <= tallos_totales"}),
    "lotes": (["recepcion_linea_id"], {"recepcion_linea_id": "recepcion_lineas", "variedad_id": "variedades"},
        {"tallos_no_negativos": "tallos_iniciales >= 0"}),
    "recepcion_devoluciones": (["linea_id", "motivo_id"], {"linea_id": "recepcion_lineas", "motivo_id": "motivos_devolucion"},
        {"tallos_no_negativos": "tallos >= 0"}),
    "pedidos": (["cliente_id", "fecha_pedido"], {"cliente_id": "clientes"},
        {"fecha_en_rango": ENTRE_FECHAS.format(c="fecha_pedido"), "despacho_despues_del_pedido": "fecha_despacho >= fecha_pedido",
         "estado_conocido": "estado in ('despachado','anulado')"}),
    "pedido_lineas": (["pedido_id", "producto_id"], {"pedido_id": "pedidos", "producto_id": "productos", "variedad_id": "variedades"},
        {"bonches_positivos": "bonches > 0", "precio_positivo": "precio_tallo > 0"}),
    "facturas": (["cliente_id", "fecha", "total"], {"cliente_id": "clientes"},
        {"fecha_en_rango": ENTRE_FECHAS.format(c="fecha"), "total_no_negativo": "total >= 0",
         "vence_despues_de_emitida": "fecha_vencimiento >= fecha", "estado_conocido": "estado in ('emitida','anulada')",
         "total_igual_a_sus_lineas": "abs(total - suma_lineas) <= 0.02"}),
    "factura_lineas": (["factura_id"], {"factura_id": "facturas", "variedad_id": "variedades"},
        {"cantidad_positiva": "cantidad > 0", "precio_positivo": "precio_unitario > 0"}),
}

# ================= 1. Estado actual = ultima foto + cambios del CDC =================
cambios = spark.read.parquet(f"{BRONZE}/cdc/")

def marca_de(fecha):
    """Ultimo seq del CDC que ya estaba dentro de la foto. Las fotos antiguas no tienen marca: vale 0 (se aplica todo)."""
    try:
        marcas = spark.read.parquet(f"{BRONZE}/erp/_marca/").where(F.col("fecha_carga") == fecha)
    except AnalysisException:
        return 0
    return marcas.first()["seq_desde"] if marcas.count() else 0

def actual(tabla):
    foto = spark.read.parquet(f"{BRONZE}/erp/{tabla}/")
    ultima = foto.agg(F.max("fecha_carga")).first()[0]
    foto = foto.where(F.col("fecha_carga") == ultima).drop("fecha_carga")
    orden = Window.partitionBy("fila_id").orderBy(F.col("seq").desc())
    posteriores = cambios.where((F.col("tabla") == tabla) & (F.col("seq") > marca_de(ultima)))
    ult = posteriores.withColumn("n", F.row_number().over(orden)).where("n = 1")
    nuevas = ult.where("operacion <> 'DELETE'").select(F.from_json("datos", foto.schema).alias("d")).select("d.*")
    return foto.join(ult.select(F.col("fila_id").alias("id")), "id", "left_anti").unionByName(nuevas)

datos = {t: actual(t).cache() for t in CONTRATO}
leidas = {t: df.count() for t, df in datos.items()}
def exigir_filas(vacias):
    """Con 0 filas no hay porcentaje que calcular. Algo vacio no es algo bueno: publicarlo borraria lo que habia."""
    if vacias:
        raise RuntimeError(f"Llego sin filas: {vacias}")

exigir_filas([t for t, n in leidas.items() if n == 0])
unificadas = {t: 0 for t in CONTRATO}
rechazos = []   # (tabla, motivo, fila original en JSON)

def apartar(tabla, df, motivo):
    rechazos.append(df.select(F.lit(tabla).alias("tabla"), motivo.alias("motivo"),
                              F.to_json(F.struct(*[c for c in df.columns if c != "_motivo"])).alias("fila")))

# ================= 2. Unificar duplicados =================
limpio = lambda c: F.upper(F.trim(F.regexp_replace(c, r"\s+", " ")))

# Paises: se comparan sin tildes, mayusculas ni espacios sobrantes y se muestran con su nombre oficial.
# Uno desconocido (o vacio) no aparta al cliente, porque arrastraria sus facturas: queda "Por revisar" y se avisa.
def clave_pais(c):
    sin_marcas = F.regexp_replace(F.regexp_replace(c, r"\p{Mn}", ""), r"[\s\p{Z}]+", " ")
    return F.translate(F.upper(F.trim(sin_marcas)), "ÁÀÂÄÃÉÈÊËÍÌÎÏÓÒÔÖÕÚÙÛÜÑÇ", "AAAAAEEEEIIIIOOOOOUUUUNC")

paises = (spark.createDataFrame([(p,) for p in NEGOCIO["paises"]], "pais_oficial string")
          .withColumn("clave_pais", clave_pais(F.col("pais_oficial"))).cache())
if paises.select("clave_pais").distinct().count() != len(NEGOCIO["paises"]):
    raise RuntimeError("La lista de paises tiene nombres repetidos")
datos["clientes"] = (datos["clientes"].withColumnRenamed("pais", "pais_original")
                     .withColumn("clave_pais", clave_pais(F.col("pais_original")))
                     .join(F.broadcast(paises), "clave_pais", "left")
                     .withColumn("pais", F.coalesce("pais_oficial", F.lit(NEGOCIO["pais_desconocido"]))))

# Regla 1: mismo ID fiscal = mismo cliente; gana el que tiene mas facturas
uso = datos["facturas"].groupBy(F.col("cliente_id").alias("id")).count()
grupo = Window.partitionBy("clave").orderBy(F.col("count").desc(), "id")
marcados = (datos["clientes"].join(uso, "id", "left").fillna(0, ["count"])
            .withColumn("clave", F.coalesce("id_fiscal", F.concat_ws("|", limpio("nombre"), "clave_pais")))
            .withColumn("principal", F.first("id").over(grupo)))
mapa_clientes = marcados.select(F.col("id").alias("original"), "principal").cache()
datos["clientes"] = (marcados.where("id = principal").drop("count", "clave", "principal", "clave_pais", "pais_oficial")
                     .withColumn("nombre", F.trim(F.regexp_replace("nombre", r"\s+", " "))))

# Regla 3: variedades por similitud contra las oficiales (las que tienen productos)
usadas = datos["productos"].select(F.col("variedad_id").alias("id")).distinct()
oficiales = datos["variedades"].join(usadas, "id", "left_semi").select(F.col("id").alias("oficial_id"), F.col("nombre").alias("oficial"))

def parecido(nombres):
    """Para cada nombre escrito, la variedad oficial mas parecida (minimo 0.8 de similitud)."""
    pares = nombres.crossJoin(oficiales).withColumn("sim", 1 - F.levenshtein(limpio("escrito"), limpio("oficial"))
                                                    / F.greatest(F.length(limpio("escrito")), F.length(limpio("oficial"))))
    mejor = Window.partitionBy("escrito").orderBy(F.col("sim").desc())
    return pares.withColumn("n", F.row_number().over(mejor)).where("n = 1 and sim >= 0.8").select("escrito", "oficial", "oficial_id")

nombres_v = datos["variedades"].select("id", F.col("nombre").alias("escrito"))
mapa_variedades = (nombres_v.join(parecido(nombres_v.select("escrito").distinct()), "escrito", "left")
                   .select(F.col("id").alias("original"), F.coalesce("oficial_id", "id").alias("principal"), "escrito", "oficial").cache())
datos["variedades"] = datos["variedades"].join(oficiales.select(F.col("oficial_id").alias("id")), "id", "left_semi")
for t in ("clientes", "variedades"):
    unificadas[t] = leidas[t] - datos[t].count()

def reapuntar(df, columna, mapa):
    """Cambia los ID repetidos por el ID principal."""
    m = mapa.select(F.col("original").alias(columna), "principal")
    return df.join(m, columna, "left").withColumn(columna, F.coalesce("principal", columna)).drop("principal")

for t, (_, padres, _r) in CONTRATO.items():
    for col, padre in padres.items():
        if padre == "clientes":   datos[t] = reapuntar(datos[t], col, mapa_clientes)
        if padre == "variedades": datos[t] = reapuntar(datos[t], col, mapa_variedades)

sumas = datos["factura_lineas"].groupBy(F.col("factura_id").alias("id")).agg(F.sum("base").alias("suma_lineas"))
datos["facturas"] = datos["facturas"].join(sumas, "id", "left").fillna(0, ["suma_lineas"])

# ================= 3. Aplicar el contrato: lo que no cumple va a cuarentena =================
validas = {}
for t, (obligatorias, padres, reglas) in CONTRATO.items():
    df = datos[t]
    fallos = [F.when(F.col(c).isNull(), F.lit(f"falta_{c}")) for c in ["id"] + obligatorias]
    fallos += [F.when(~F.coalesce(F.expr(cond), F.lit(False)), F.lit(nombre)) for nombre, cond in reglas.items()]
    for col, padre in padres.items():          # integridad referencial: el padre debe existir y ser valido
        p = validas[padre].select(F.col("id").alias(col), F.lit(1).alias(f"_hay_{col}"))
        df = df.join(p, col, "left")
        fallos.append(F.when(F.col(col).isNotNull() & F.col(f"_hay_{col}").isNull(), F.lit(f"sin_padre_{padre}")))
    unico = Window.partitionBy("id").orderBy(F.lit(1))
    df = df.withColumn("_n", F.row_number().over(unico))
    fallos.append(F.when(F.col("_n") > 1, F.lit("id_repetido")))
    df = df.withColumn("_motivo", F.concat_ws(", ", *fallos)).drop("_n", "suma_lineas", *[f"_hay_{c}" for c in padres]).cache()
    apartar(t, df.where("_motivo <> ''"), F.col("_motivo"))
    validas[t] = df.where("_motivo = ''").drop("_motivo").cache()

# ================= 4. Excel: duplicados exactos, fechas, nombres y rangos =================
def a_fecha(c):
    return F.coalesce(*[F.to_date(F.try_to_timestamp(F.col(c), F.lit(f))) for f in ("yyyy-MM-dd", "dd/MM/yyyy", "dd-MM-yy")])

EXCEL = {   # tipo: (columna fecha, columnas numericas que deben ser positivas)
    "cosecha": ("fecha", ["largo", "tallos"]),
    "mermas":  ("fecha", ["tallos"]),
    "precios": ("vigente_desde", ["largo", "precio_por_tallo"]),
}
def filas_esperadas(patron):
    """Filas que deben entrar y archivos vigentes sin ninguna: elige por nombre la ultima carga de cada archivo y cuenta solo esos archivos.
    No usa el filtro de abajo a proposito: es el control que lo vigila."""
    vigentes = {}   # archivo: (fecha de carga, ruta, la misma ruta como la muestra _metadata)
    for ruta, visible in spark.read.format("binaryFile").load(patron).select("path", "_metadata.file_path").collect():
        carga = re.search(r"fecha_carga=(\d{4}-\d{2}-\d{2})/", ruta)
        archivo = ruta.rsplit("/", 1)[1]
        vigentes[archivo] = max(vigentes.get(archivo, ("", "")), (carga.group(1) if carga else "", ruta, visible))
    filas = (spark.read.option("header", True).csv([ruta for _, ruta, _v in vigentes.values()])
             .groupBy(F.col("_metadata.file_path").alias("f")).count().collect())
    con_filas = {r["f"] for r in filas}
    return sum(r["count"] for r in filas), [a for a, (_, _r, visible) in vigentes.items() if visible not in con_filas]

por_archivo = {}   # tabla/archivo: (filas leidas, filas en cuarentena)
for tipo, (col_fecha, numeros) in EXCEL.items():
    t = f"excel_{tipo}"
    patron = f"{BRONZE}/excel_csv/{tipo}/*/*.csv"
    crudo = spark.read.option("header", True).csv(patron)
    crudo = crudo.toDF(*[c.lower().replace(" ", "_") for c in crudo.columns])
    # Cada archivo puede llegar en varias cargas (fecha_carga=...): solo vale la mas reciente, completa
    ruta = F.col("_metadata.file_path")
    crudo = (crudo.withColumn("_archivo", F.regexp_extract(ruta, r"([^/]+)\.csv$", 1))
                  .withColumn("_carga", F.regexp_extract(ruta, r"fecha_carga=(\d{4}-\d{2}-\d{2})", 1)))
    crudo = (crudo.withColumn("_ultima", F.max("_carga").over(Window.partitionBy("_archivo")))
                  .where("_carga = _ultima").drop("_carga", "_ultima"))
    leidas[t], unificadas[t] = crudo.count(), 0
    esperadas, vacios = filas_esperadas(patron)
    exigir_filas([f"{t}/{a}" for a in vacios])
    if leidas[t] != esperadas:
        raise RuntimeError(f"{t}: entraron {leidas[t]} filas y los archivos vigentes tienen {esperadas}")
    columnas = [c for c in crudo.columns if c != "_archivo"]      # el archivo no cuenta para saber si dos filas son identicas
    iguales = Window.partitionBy(*columnas).orderBy(F.lit(1))
    num = (crudo.withColumn("_n", F.row_number().over(iguales))
           .withColumn("posible_duplicado", F.count(F.lit(1)).over(Window.partitionBy(*columnas)) > 1)).cache()
    if DUPLICADOS == "apartar":
        apartar(t, num.where("_n > 1").drop("_n", "posible_duplicado", "_archivo"), F.lit("duplicado_exacto"))
        num = num.where("_n = 1")
    df = num.drop("_n").withColumnRenamed("variedad", "escrito")
    df = df.join(parecido(df.select("escrito").distinct()), "escrito", "left")
    fecha = a_fecha(col_fecha)
    fallos = [F.when(fecha.isNull(), F.lit("fecha_ilegible")),
              F.when(fecha > F.current_date(), F.lit("fecha_futura")),
              F.when(F.col("oficial").isNull(), F.lit("variedad_desconocida"))]
    fallos += [F.when(~F.coalesce(F.expr(f"try_cast({c} as double) > 0"), F.lit(False)), F.lit(f"{c}_no_valido")) for c in numeros]
    df = df.withColumn("_motivo", F.concat_ws(", ", *fallos)).cache()
    entraron = {r["_archivo"]: r["count"] for r in crudo.groupBy("_archivo").count().collect()}
    quedaron = {r["_archivo"]: r["count"] for r in df.where("_motivo = ''").groupBy("_archivo").count().collect()}
    por_archivo |= {f"{t}/{a}.csv": (n, n - quedaron.get(a, 0)) for a, n in entraron.items()}
    apartar(t, df.where("_motivo <> ''").drop("oficial", "oficial_id", "_archivo"), F.col("_motivo"))
    ok = df.where("_motivo = ''").drop("_motivo", "_archivo").withColumn(col_fecha, fecha)
    for c in numeros:
        ok = ok.withColumn(c, F.col(c).cast("decimal(10,4)" if c == "precio_por_tallo" else "int"))
    validas[t] = (ok.withColumnRenamed("escrito", "variedad_escrita").withColumnRenamed("oficial", "variedad")
                    .withColumnRenamed("oficial_id", "variedad_id")).cache()

# ================= 5. Todos los controles =================
# Primero se comprueba todo y despues se escribe: si algo falla, silver queda como estaba. Solo se escriben
# cuarentena y calidad, para poder ver que paso.
cuarentena = reduce(lambda a, x: a.unionByName(x), rechazos).withColumn("_procesado_en", F.current_timestamp()).cache()
malas = {r["tabla"]: r["count"] for r in cuarentena.groupBy("tabla").count().collect()}
informe = []
for t, df in validas.items():
    v, c, u = df.count(), malas.get(t, 0), unificadas[t]
    informe.append((t, leidas[t], v, c, u, leidas[t] == v + c + u))
calidad = spark.createDataFrame(informe, "tabla string, leidas long, validas long, cuarentena long, unificadas long, cuadra boolean")
escribir(cuarentena, "cuarentena")
escribir(calidad.withColumn("_procesado_en", F.current_timestamp()), "calidad")
calidad.show(30, False)

descuadres = [f[0] for f in informe if not f[5]]
if descuadres:
    raise RuntimeError(f"No cuadra: {descuadres}")

# El limite se mira en cada tabla y en cada archivo Excel, nunca sobre el total: uno pequeno y danado no se esconde
partes = {t: (leidas[t], malas.get(t, 0)) for t in validas} | por_archivo
pasadas = [f"{p}: {c} de {n} filas ({100 * c / n:.1f} %)" for p, (n, c) in partes.items() if c > LIMITE * n]
if pasadas:
    raise RuntimeError(f"Cuarentena sobre el limite de {float(100 * LIMITE):g} %: {'; '.join(pasadas)}")

# ================= 6. Escribir =================
for t, df in validas.items():
    escribir(df.withColumn("_procesado_en", F.current_timestamp()), t)
escribir(mapa_clientes.where("original <> principal"), "mapa_clientes")
escribir(mapa_variedades.where("original <> principal"), "mapa_variedades")

sin_pais = validas["clientes"].where(F.col("pais") == NEGOCIO["pais_desconocido"])
avisos = sin_pais.agg(F.lit("clientes_con_pais_por_revisar").alias("aviso"), F.count(F.lit(1)).alias("cantidad"),
                      F.concat_ws(", ", F.sort_array(F.collect_set(F.coalesce("pais_original", F.lit("(vacio)"))))).alias("detalle"))
escribir(avisos.withColumn("_procesado_en", F.current_timestamp()), "avisos")
aviso = avisos.first()
if aviso["cantidad"]:
    print(f"AVISO: {aviso['cantidad']} clientes con pais por revisar: {aviso['detalle']}")
