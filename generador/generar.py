"""Mision 2: datos SINTETICOS de una floricola, con errores a proposito.
Uso: pip install openpyxl ; python generar.py"""
import bisect, csv, json, random, uuid, datetime as dt, pathlib
from openpyxl import Workbook
random.seed(42)
CONFIG = pathlib.Path(__file__).resolve().parents[1] / "config"
PRECIOS = json.loads((CONFIG / "precios.json").read_text(encoding="utf-8"))
SAN_VALENTIN = json.loads((CONFIG / "negocio.json").read_text(encoding="utf-8"))["san_valentin"]
VENTANAS = {"san_valentin": [SAN_VALENTIN["inicio"], SAN_VALENTIN["fin"]], **PRECIOS["ventanas"]}
D = dt.date; td = dt.timedelta
out = pathlib.Path("salida"); (out/"csv").mkdir(parents=True, exist_ok=True); (out/"excel").mkdir(exist_ok=True)
nid = lambda: str(uuid.UUID(int=random.getrandbits(128), version=4))
T = {}
def fila(tabla, **c):
    T.setdefault(tabla, []).append(c); return c
EMP = nid(); INICIO, FIN = D(2024,1,1), D(2026,12,23)

# ---------- catalogos (con duplicados mal escritos a proposito) ----------
buenas = ["Freedom","Explorer","Vendela","Mondial","Pink Floyd","High & Magic"]
var = [fila("variedades", id=nid(), empresa_id=EMP, nombre=n, activo=True) for n in buenas]
sucias = [fila("variedades", id=nid(), empresa_id=EMP, nombre=n, activo=True) for n in ["Fredom","EXPLORER ","vendela","Mondal"]]
igual = {sucias[0]["id"]:var[0], sucias[1]["id"]:var[1], sucias[2]["id"]:var[2], sucias[3]["id"]:var[3]}
prods = []
for v in var:
    for largo in (40,50,60,70):
        prods.append(fila("productos", id=nid(), empresa_id=EMP, codigo=f"P{len(prods)+1:03}",
            nombre_comercial=f"{v['nombre']} {largo}cm", es_compuesto=False, variedad_id=v["id"], largo_cm=largo, tallos_por_ramo=25, activo=True))
paises = ["Estados Unidos","Rusia","Paises Bajos","Espana","Canada","Kazajistan"]
clientes = []
for i in range(1,41):
    clientes.append(fila("clientes", id=nid(), empresa_id=EMP, nombre=f"Cliente Demo {i:02}", tipo="exportacion",
        pais=random.choice(paises), id_fiscal=f"DEMO-{i:05}", correo=f"cliente{i:02}@example.com", activo=True))
dup = {}
for c in random.sample(clientes, 6):   # el mismo cliente registrado dos veces
    n = fila("clientes", **{**c, "id":nid(), "nombre":random.choice([c["nombre"].upper(), c["nombre"]+" ", c["nombre"].replace(" Demo","  Demo")]), "correo":None})
    dup[c["id"]] = n
caen = {c["id"] for c in random.sample(clientes, 6)}   # compran menos en 2026

# Calibrado de forma aproximada con cifras publicas del sector (Expoflores / prensa, 2024-2026):
# crecimiento anual de un digito, San Valentin ~30% del ingreso del anio, Dia de la Madre segundo pico,
# sobretasa de EE.UU. desde agosto 2025 y problemas de clima antes de San Valentin 2026. La finca es inventada.
NIVEL   = {2024:1.00,2025:1.02,2026:1.14}    # tendencia anual de la finca, desigual a proposito
PICO_SV = {2024:4.41,2025:3.78,2026:4.07}
PICO_DM = {2024:2.1, 2025:2.4, 2026:2.2}
ARANCEL = D(2025,8,7)
EVENTOS = [(D(2024,9,16), D(2024,11,10), .82),   # sequia
           (D(2025,6,9), D(2025,6,22), .60),     # paro de carga
           (D(2026,3,9), D(2026,3,22), .72),     # problema logistico
           (D(2026,9,14), D(2026,9,20), 1.55)]   # pedido grande puntual
def rampa(f, ini, fin, alto):
    if ini <= f <= fin: return alto
    d = min(abs((f-ini).days), abs((f-fin).days))
    return 1 + (alto-1)*max(0, 1-d/8)
def temporada(f):
    j = (f.year-2024)*2 % 5 - 2                   # el pico no cae igual cada anio
    return max(rampa(f, D(f.year,1,24)+td(days=j), D(f.year,2,8)+td(days=j//2), PICO_SV[f.year]),
               rampa(f, D(f.year,4,24)-td(days=j), D(f.year,5,4), PICO_DM[f.year]))
semana, x = [], 0.0
for i in range((FIN-INICIO).days//7 + 3):
    x = .65*x + random.gauss(0, .13); semana.append(2.718**x)
MES = [1.02,1.0,1.06,1.0,.98,.90,.84,.88,1.0,1.04,1.07,1.10]
_dem = {}
def factor(f):
    if f not in _dem:
        evento = 1.0
        for a,b,m in EVENTOS:
            if a <= f <= b: evento *= m
        t = temporada(f)
        _dem[f] = NIVEL[f.year] * t * (MES[f.month-1] if t < 1.3 else 1) * semana[min((f-INICIO).days//7, len(semana)-1)] * random.lognormvariate(0,.22) * evento
    return _dem[f]

# clientes: pocos grandes y muchos pequenos; unos llegan, otros se van
originales = clientes[:40]
peso = {c["id"]: random.paretovariate(1.3) for c in originales}
alta = {c["id"]: INICIO for c in originales}
for c in random.sample(originales, 9):
    alta[c["id"]] = INICIO + td(days=random.randint(90, 900))
# variedades: la popularidad cambia con el tiempo
pop0 = dict(zip([v["id"] for v in var], [34,18,16,14,11,7]))
deriva = dict(zip([v["id"] for v in var], [-.06,.02,-.12,.04,.30,.22]))
def gusto(p, f):
    v = p["variedad_id"]
    g = pop0[v] * (1+deriva[v])**((f-INICIO).days/365)
    if temporada(f) > 1.5 and v in (var[0]["id"], var[1]["id"]): g *= 2.3   # rojas en San Valentin
    return g * {40:.8, 50:1.3, 60:1.2, 70:.6}[p["largo_cm"]]

# ---------- recepcion, lotes y mermas ----------
motivos = [fila("motivos_devolucion", id=nid(), empresa_id=EMP, nombre=m, activo=True) for m in ["Botritis","Tallo torcido","Boton abierto","Dano mecanico","Trips"]]
cultivos = [fila("cultivos", id=nid(), empresa_id=EMP, codigo=f"C{i}", nombre=f"Cultivo Demo {i}", es_propio=i==1, activo=True) for i in range(1,5)]
# Las lineas de cosecha se rehacen despues de las ventas, con su propio generador (rng_cosecha).
# Este bloque recorre el mismo azar global que el generador anterior: asi pedidos y facturas no cambian.
# Sus lineas se descartan; las cabeceras de recepcion si se conservan.
rng_cosecha = random.Random(2024)
ids_c = lambda: str(uuid.UUID(int=rng_cosecha.getrandbits(128), version=4))
for k in ("recepcion_lineas", "lotes", "recepcion_devoluciones"): T.setdefault(k, [])
cosecha, mermas = [], []
f, nrec = INICIO, 0
dias_cosecha, recepciones_del_dia = [], {}
while f <= FIN:
    if f.weekday() != 6:
        dias_cosecha.append(f)
        for _ in range(2):
            nrec += 1; cul = random.choice(cultivos)
            rec = fila("recepciones", id=nid(), empresa_id=EMP, numero=nrec, cultivo_id=cul["id"], fecha=f, estado="cerrada", anulado_en=None, modificado_en=f"{f} 12:00:00")
            recepciones_del_dia.setdefault(f, []).append((rec, cul))
            for _ in range(random.randint(2,4)):          # azar de la linea anterior, descartada
                random.choice(var); random.choice((40,50,60,70))
                tallos = int(random.randint(8,30)*25*factor(f+td(days=4)))
                lluvia = 1.6 if f.month in (3,4,5) else 1.0
                clima = 1.9 if D(2025,12,10) <= f <= D(2026,1,15) else 1.0
                rech = int(tallos*min(.2, random.betavariate(2,45)*lluvia*clima))
                nid(); nid()
                if rech: random.choice(motivos); nid()
    f += td(days=1)

# ---------- precios (fuentes en docs/investigacion-precios.md) ----------
def epoca(f):
    return next((e for e, (ini, fin) in VENTANAS.items() if ini <= f.strftime("%m-%d") <= fin), "no_festivo")
def precio_objetivo(f):
    """Precio promedio por tallo de la epoca, llevado al anio. Fuera de fiestas, con el indice del mes."""
    e = epoca(f)
    mes = PRECIOS["indice_mes_no_festivo"][str(f.month)] if e == "no_festivo" else 1
    return PRECIOS["precio_epoca"][e] * PRECIOS["factor_anio"][str(f.year)] * mes
def relativo(vid, largo):
    """Cuanto vale un tallo segun largo y variedad, frente a Freedom de 60 cm."""
    return PRECIOS["factor_largo"][str(largo)] * PRECIOS["factor_variedad"][nombre_de[canonica(vid)]]
canonica = lambda vid: igual[vid]["id"] if vid in igual else vid
nombre_de = {x["id"]: x["nombre"] for x in var}

# ---------- pedidos y facturas ----------
# Primero se arman las ventas sin precio; el precio necesita el promedio de toda la epoca (se pone mas abajo).
f, nped, nfac = INICIO, 0, 0
por_poner, facturadas = [], {}   # (fecha, linea de pedido, ruido) / factura: (cabecera, [(linea, linea de pedido)])
while f <= FIN:
    activos = [c for c in originales if alta[c["id"]] <= f]
    pesos = [peso[c["id"]] * (max(.1, 1-f.month/12) if f.year==2026 and c["id"] in caen else 1)
             * (.85 if f >= ARANCEL and c["pais"]=="Estados Unidos" else 1) for c in activos]
    n = 0 if f.weekday()==6 else round(random.gauss(3.9, .9) * factor(f) * [1.25,1.1,1.0,1.1,1.0,.55,0][f.weekday()])
    for _ in range(max(0, n)):
        c = random.choices(activos, pesos)[0]
        cid = dup[c["id"]]["id"] if c["id"] in dup and random.random() < .3 else c["id"]
        nped += 1; anul = random.random() < .03
        ped = fila("pedidos", id=nid(), empresa_id=EMP, numero=nped, tipo="normal", cliente_id=cid, fecha_pedido=f-td(days=random.randint(2,10)), fecha_despacho=f,
            estado="anulado" if anul else "despachado", anulado_en=f"{f} 09:00:00" if anul else None, modificado_en=f"{f} 18:00:00")
        lineas = []
        grande = min(4.0, peso[c["id"]]**.5)
        for _ in range(random.choices((1,2,3,4,5,6),(30,28,20,12,6,4))[0]):
            p = random.choices(prods, [gusto(x,f) for x in prods])[0]; bon = max(2, int(random.lognormvariate(2.6,.6)*grande*.7))
            # variacion por venta: es ruido de simulacion, no un dato
            ruido = random.uniform(1-PRECIOS["ruido_por_venta"], 1+PRECIOS["ruido_por_venta"])
            vid = p["variedad_id"]
            malas = [k for k,b in igual.items() if b["id"]==vid]
            if malas and random.random() < .08: vid = malas[0]
            pl = fila("pedido_lineas", id=nid(), empresa_id=EMP, pedido_id=ped["id"], producto_id=p["id"], variedad_id=vid, largo_cm=p["largo_cm"], tallos_por_bonche=25, bonches=bon, precio_tallo=None)
            lineas.append((vid, p["largo_cm"], bon*25, pl))
            por_poner.append((f, pl, ruido))
        nfac += 1
        fac = fila("facturas", id=nid(), empresa_id=EMP, secuencial=nfac, numero=f"001-001-{nfac:09}", cliente_id=cid, fecha=f, fecha_vencimiento=f+td(days=30),
            subtotal=None, iva=0, total=None, estado="anulada" if anul else "emitida", anulado_en=f"{f} 09:00:00" if anul else None, modificado_en=f"{f} 18:00:00")
        for vid, largo, q, pl in lineas:
            fl = fila("factura_lineas", id=nid(), empresa_id=EMP, factura_id=fac["id"], rubro="flor", variedad_id=vid, largo_cm=largo, cantidad=q, precio_unitario=None, base=None, iva=0)
            facturadas.setdefault(fac["id"], (fac, []))[1].append((fl, pl))
    f += td(days=1)

# Precio de cada linea. El dato de la tesis es un promedio sin largo ni variedad: se divide para el promedio ponderado
# de esos factores en la epoca y anio (facturas emitidas), y asi el promedio vendido vuelve a dar el valor de la tesis.
sumas = {}
for fac, pares in facturadas.values():
    if fac["estado"] == "emitida":
        for fl, _ in pares:
            t = sumas.setdefault((fac["fecha"].year, epoca(fac["fecha"])), [0, 0])
            t[0] += fl["cantidad"]*relativo(fl["variedad_id"], fl["largo_cm"]); t[1] += fl["cantidad"]
norma = {k: a/b for k, (a, b) in sumas.items()}
for f, pl, ruido in por_poner:
    pl["precio_tallo"] = round(precio_objetivo(f) * relativo(pl["variedad_id"], pl["largo_cm"]) / norma[(f.year, epoca(f))] * ruido, 4)
for fac, pares in facturadas.values():
    for fl, pl in pares:
        fl["precio_unitario"] = pl["precio_tallo"]; fl["base"] = round(fl["cantidad"]*fl["precio_unitario"], 2)
    fac["subtotal"] = fac["total"] = round(sum(fl["base"] for fl, _ in pares), 2)

# ---------- cosecha: la finca cosecha lo que vende ----------
# Cada venta (factura emitida) sale de cosecha de los 7 dias previos, contando el mismo dia.
# Se asigna cada venta a un dia de cosecha; luego se arman las lineas con un sobrante de 0 a 12 %.
factura_de = {x["id"]: x for x in T["facturas"]}
ventas = {}
for fl in T["factura_lineas"]:
    fa = factura_de[fl["factura_id"]]
    if fa["estado"] == "emitida":
        k = (canonica(fl["variedad_id"]), fl["largo_cm"], fa["fecha"])
        ventas[k] = ventas.get(k, 0) + fl["cantidad"]
asignado = {}
for v, largo, dia_venta in sorted(ventas, key=lambda k: (k[2], k[0], k[1])):
    lo = bisect.bisect_left(dias_cosecha, dia_venta - td(days=6))
    hi = bisect.bisect_right(dias_cosecha, dia_venta)
    d = rng_cosecha.choice(dias_cosecha[lo:hi])
    asignado[(v, largo, d)] = asignado.get((v, largo, d), 0) + ventas[(v, largo, dia_venta)]
for v, largo, d in sorted(asignado, key=lambda k: (k[2], k[0], k[1])):
    rec, cul = rng_cosecha.choice(recepciones_del_dia[d])
    exportable = asignado[(v, largo, d)]
    exportable += round(exportable * rng_cosecha.uniform(0, .12))          # sobrante
    lluvia = 1.6 if d.month in (3,4,5) else 1.0                             # botritis en epoca lluviosa
    clima = 1.9 if D(2025,12,10) <= d <= D(2026,1,15) else 1.0
    tasa = min(.2, rng_cosecha.betavariate(2,45)*lluvia*clima)
    rech = round(exportable*tasa/(1-tasa))
    tot = exportable + rech
    l = fila("recepcion_lineas", id=ids_c(), empresa_id=EMP, recepcion_id=rec["id"], variedad_id=v, largo_cm=largo,
        tallos_totales=tot, tallos_exportacion=exportable, tallos_nacional=rech)
    fila("lotes", id=ids_c(), empresa_id=EMP, codigo=f"L{len(T['lotes'])+1:06}", recepcion_linea_id=l["id"], variedad_id=v,
        largo_cm=largo, tallos_iniciales=exportable, fecha_ingreso=d)
    if rech:
        m = rng_cosecha.choice(motivos)
        fila("recepcion_devoluciones", id=ids_c(), empresa_id=EMP, linea_id=l["id"], motivo_id=m["id"], tallos=rech)
        mermas.append((d, cul["nombre"], nombre_de[v], rech, m["nombre"]))
    cosecha.append((d, cul["nombre"], nombre_de[v], largo, tot))

# ---------- base de origen: esquema y carga ----------
def tipo(col, vals):
    v = next((x for x in vals if x is not None), None)
    if col == "id" or col.endswith("_id"): return "uuid"
    if col.endswith("_en"): return "timestamp"
    if isinstance(v,bool): return "boolean"
    if isinstance(v,int) and col not in ("precio_tallo","precio_unitario","base","subtotal","iva","total"): return "integer"
    if isinstance(v,(float,int)): return "numeric(14,4)"
    if isinstance(v,D): return "date"
    return "text"
ddl, carga = ["-- Esquema de origen simplificado, datos sinteticos"], []
for t, filas in T.items():
    cols = list(filas[0])
    ddl.append(f"create table {t} (\n  " + ",\n  ".join(f"{c} {tipo(c,[r[c] for r in filas])}{' primary key' if c=='id' else ''}" for c in cols) + "\n);")
    with open(out/"csv"/f"{t}.csv","w",newline="",encoding="utf-8") as h:
        w = csv.writer(h); w.writerow(cols); w.writerows([["" if r[c] is None else r[c] for c in cols] for r in filas])
    carga.append(f"\\copy {t} from 'csv/{t}.csv' with (format csv, header true)")
(out/"01_esquema.sql").write_text("\n".join(ddl)+"\n", encoding="utf-8")
(out/"02_cargar.sql").write_text("\n".join(carga)+"\n", encoding="utf-8")

# ---------- Excel rebeldes: fechas mezcladas, nombres mal escritos, filas repetidas ----------
def fecha(d): return random.choice([d, d.strftime("%d/%m/%Y"), d.strftime("%Y-%m-%d"), d.strftime("%d-%m-%y")])
def nombre(n): return random.choice([n]*8 + [n.upper(), n.lower()+" ", n.replace("ee","e")])
def excel(archivo, cab, filas):
    wb = Workbook(); h = wb.active; h.append(cab)
    for r in filas:
        h.append(r)
        if random.random() < .02: h.append(r)
    wb.save(out/"excel"/archivo)
for anio in (2024,2025,2026):
    excel(f"cosecha_{anio}.xlsx", ["Fecha","Finca","Variedad","Largo","Tallos"], [[fecha(a),b,nombre(c),d,e] for a,b,c,d,e in cosecha if a.year==anio])
    excel(f"mermas_{anio}.xlsx", ["Fecha","Finca","Variedad","Tallos","Motivo"], [[fecha(a),b,nombre(c),d,e] for a,b,c,d,e in mermas if a.year==anio])
excel("precios.xlsx", ["Variedad","Largo","Precio por tallo","Vigente desde"],
      # lista de precios de cada anio: precio no festivo, sin indice de mes ni variacion por venta
      [[nombre(v["nombre"]), l, round(PRECIOS["precio_epoca"]["no_festivo"]*PRECIOS["factor_anio"][str(a)]*relativo(v["id"], l)
                                      / norma[(a, "no_festivo")], 4), fecha(D(a,1,1))]
       for a in (2024,2025,2026) for v in var for l in (40,50,60,70)])
for t, filas in T.items(): print(f"{t:24}{len(filas):>7}")
