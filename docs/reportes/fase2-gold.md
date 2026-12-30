# Fase 2: gold en local

> **Reemplazado en parte** por [fase2-precios.md](fase2-precios.md): los clientes ahora se miden en tallos, la proyección usa
> el mismo corte en ambos años y existe `fact_pedidos`.

Fecha: 29 de diciembre de 2026. Datos sintéticos. Todo corrió en Docker con Parquet; **no se tocó AWS**.

**Resultado:** las 11 tablas de gold se construyen y todas las cifras de control coinciden. Cinco de las siete preguntas del
diccionario se responden por completo con gold; la de clientes tiene dos definiciones por confirmar y la de días de despacho
todavía necesita silver (sección 5).

Datos usados: los del generador más los 4 cambios del CDC que hay en AWS (facturas 5130, 5131 y 5133 anuladas, y
`Cliente Demo 36` a `Canadá`), rehechos a mano a partir del reporte anterior. No se copió nada de AWS.

**Actualizado con los precios nuevos** ([fuentes](../investigacion-precios.md)). Cambiaron solo los montos, y hay un cliente más en
"sube". Las cifras en tallos y facturas son las mismas.

## 1. Cifras de control

| Cifra | Esperada | Obtenida |
| --- | --- | --- |
| Tallos vendidos | 5 804 625 | 5 804 625 |
| Tallos exportables / rechazados | 6 162 419 / 332 745 | 6 162 419 / 332 745 |
| Líneas de cosecha / de rechazo | 6678 / 6667 | 6678 / 6667 |
| Facturas emitidas / anuladas | 4976 / 157 | 4976 / 157 |
| Clientes / en Canadá | 40 / 11 | 40 / 11 |
| Temporada 2024 / 2025 / 2026 | 390 250 / 548 475 / 529 100 | 390 250 / 548 475 / 529 100 |
| Crecimiento g | 1.1144 | 1.1144 |
| San Valentín 2027, esperado | 603 637 | 603 637 |
| San Valentín 2027, rango | 540 112 a 681 162 | 540 112 a 681 162 |

g usa las ventas del **año completo**. Con solo las temporadas sería 1.1644 y no daría tus cifras.

Salida del job: cada total se calcula dos veces, desde silver y desde gold.

```text
OK    ventas: lineas, tallos, monto: silver 12,312 | 5,804,625 | 1,879,547.66 / gold 12,312 | 5,804,625 | 1,879,547.66
OK    anuladas: lineas, tallos, monto: silver 383 | 162,650 | 52,939.90 / gold 383 | 162,650 | 52,939.90
OK    ventas + anuladas = todas las lineas: silver 12,695 | 5,967,275 | 1,932,487.56 / gold 12,695 | 5,967,275 | 1,932,487.56
OK    facturas emitidas: silver 4,976 / gold 4,976
OK    facturas anuladas: silver 157 / gold 157
OK    cosecha: lineas, totales, exportables, rechazados: silver 6,678 | 6,495,164 | 6,162,419 | 332,745 / gold 6,678 | 6,495,164 | 6,162,419 | 332,745
OK    rechazo: devoluciones, tallos: silver 6,667 | 332,745 / gold 6,667 | 332,745
OK    clientes: silver 40 / gold 40
OK    clientes en el resumen: silver 40 / gold 40
OK    variedades: silver 6 / gold 6
OK    variedades en la proyeccion: silver 6 / gold 6
OK    fincas: silver 4 / gold 4
OK    motivos: silver 5 / gold 5
dim_fecha: 1096 filas
dim_variedad: 6 filas
dim_cliente: 40 filas
dim_finca: 4 filas
dim_motivo: 5 filas
fact_ventas: 12312 filas
fact_anuladas: 383 filas
fact_cosecha: 6678 filas
fact_rechazo: 6667 filas
resumen_clientes: 40 filas
proy_san_valentin: 6 filas
```

## 2. Qué se construyó

- **Países, en `glue/silver.py`:** nombre oficial según `config/negocio.json`. Se conserva lo escrito en `pais_original`.
  Los desconocidos o vacíos quedan "Por revisar" y se cuentan en la tabla nueva `avisos`. Hoy hay 0.
- **`sql/gold/`:** un archivo por tabla, con la pregunta que responde.
- **`glue/gold.py`:** calcula las 11 tablas, comprueba y solo entonces escribe. Falla si hay claves repetidas, un hecho sin
  dimensión, totales distintos a silver o una variedad que vende más de lo que cosecha (tallos exportables).
- **Excel:** el job no lo lee, así que no puede sumarse con el ERP.
- **`infra/desplegar.sh gold`:** sube código, SQL y configuración, y publica el job `silver-a-gold`. No lo ejecuta.
- **`infra/politica-gold.json`:** lee código, configuración y silver; escribe solo en gold, en archivos y en catálogo.
  El rol **no está creado**.

## 3. Preguntas del gerente

Las consultas están en `sql/consultas/`. En Athena se corren con la base `floricola_gold`.

### 1. ¿Cuántos tallos se cosechan por variedad y mes?

Freedom es la más cosechada en enero de 2026, con 175 970 tallos. La tabla muestra la misma respuesta con las variedades en columnas.

```sql
-- ¿Cuántos tallos se cosechan por variedad y mes? (ejemplo: 2026)
select f.mes, v.nombre as variedad, sum(c.tallos_totales) as tallos
from fact_cosecha c
join dim_fecha f on f.fecha = c.fecha
join dim_variedad v on v.variedad_id = c.variedad_id
where f.anio = 2026
group by f.mes, v.nombre
order by f.mes, tallos desc
```

| Mes | Freedom | Explorer | Pink Floyd | Mondial | Vendela | High & Magic |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 175970 | 98341 | 53531 | 35971 | 35862 | 34724 |
| 2 | 119027 | 70820 | 28259 | 33332 | 34210 | 27949 |
| 3 | 38340 | 18825 | 16352 | 17602 | 18680 | 16895 |
| 4 | 92569 | 84032 | 55640 | 31849 | 24033 | 20473 |
| 5 | 54173 | 23700 | 25528 | 22523 | 20461 | 19573 |
| 6 | 42605 | 37766 | 39423 | 23730 | 21481 | 22691 |
| 7 | 34183 | 14788 | 26757 | 19082 | 15009 | 8239 |
| 8 | 27614 | 24110 | 30203 | 20517 | 21762 | 13326 |
| 9 | 45591 | 23219 | 29664 | 17748 | 10542 | 18246 |
| 10 | 36139 | 28357 | 37065 | 21982 | 20384 | 22312 |
| 11 | 36126 | 23817 | 32787 | 23100 | 13429 | 14583 |
| 12 | 25946 | 20332 | 29826 | 21073 | 13181 | 11465 |

### 2. ¿Cuánta flor se rechaza para exportación y por qué?

El 5,1 % de lo cosechado (332 745 tallos). Botritis es el primer motivo, pero los cinco están muy parejos.

```sql
-- ¿Cuánta flor se rechaza para exportación y por qué motivo? (porcentaje sobre el total cosechado)
select m.nombre as motivo, sum(r.tallos) as tallos,
       round(100.0 * sum(r.tallos) / (select sum(tallos_totales) from fact_cosecha), 2) as pct_de_lo_cosechado
from fact_rechazo r
join dim_motivo m on m.motivo_id = r.motivo_id
group by m.nombre
order by tallos desc
```

| motivo | tallos | pct_de_lo_cosechado |
| --- | --- | --- |
| Botritis | 72851 | 1.12 |
| Dano mecanico | 69261 | 1.07 |
| Tallo torcido | 64253 | 0.99 |
| Boton abierto | 63725 | 0.98 |
| Trips | 62655 | 0.96 |

### 3. ¿Cuánto se vende por país y por cliente?

España es el país que más compra. Dos clientes, el 31 y el 12, suman el 30 % de la venta.

```sql
-- ¿Cuánto se vende por país?
select c.pais, count(distinct c.cliente_id) as clientes, sum(v.tallos) as tallos, round(sum(v.monto), 2) as monto
from fact_ventas v
join dim_cliente c on c.cliente_id = v.cliente_id
group by c.pais
order by monto desc
```

| pais | clientes | tallos | monto |
| --- | --- | --- | --- |
| España | 9 | 1359625 | 440269.75 |
| Kazajistán | 7 | 1344400 | 427901.86 |
| Estados Unidos | 3 | 1283675 | 412834.97 |
| Canadá | 11 | 933125 | 308270.21 |
| Rusia | 7 | 632500 | 207787.29 |
| Países Bajos | 3 | 251300 | 82483.58 |

```sql
-- ¿Quiénes son los clientes que más compran?
select c.nombre as cliente, c.pais, round(sum(v.monto), 2) as monto
from fact_ventas v
join dim_cliente c on c.cliente_id = v.cliente_id
group by c.nombre, c.pais
order by monto desc
limit 10
```

| cliente | pais | monto |
| --- | --- | --- |
| Cliente Demo 31 | Kazajistán | 287603.18 |
| Cliente Demo 12 | Estados Unidos | 278072.16 |
| Cliente Demo 22 | España | 119458.71 |
| Cliente Demo 33 | Estados Unidos | 95151.87 |
| Cliente Demo 03 | Rusia | 76069.13 |
| Cliente Demo 15 | España | 71469.46 |
| Cliente Demo 23 | Países Bajos | 63619.10 |
| Cliente Demo 32 | Canadá | 62111.97 |
| Cliente Demo 10 | España | 59737.72 |
| Cliente Demo 16 | Kazajistán | 54406.43 |

Facturas anuladas (157 en total, 52 939,90; no son venta):

```sql
-- ¿Cuántas facturas se anularon y de qué cliente? (no cuentan como venta)
select c.nombre as cliente, count(distinct a.factura_id) as facturas_anuladas, round(sum(a.monto), 2) as monto_anulado
from fact_anuladas a
join dim_cliente c on c.cliente_id = a.cliente_id
group by c.nombre
order by facturas_anuladas desc, monto_anulado desc
limit 10
```

| cliente | facturas_anuladas | monto_anulado |
| --- | --- | --- |
| Cliente Demo 31 | 13 | 7399.40 |
| Cliente Demo 12 | 12 | 5753.49 |
| Cliente Demo 22 | 11 | 3444.38 |
| Cliente Demo 03 | 9 | 3041.49 |
| Cliente Demo 34 | 8 | 3712.99 |
| Cliente Demo 15 | 8 | 2683.01 |
| Cliente Demo 08 | 6 | 2369.15 |
| Cliente Demo 19 | 6 | 2291.99 |
| Cliente Demo 35 | 6 | 1485.28 |
| Cliente Demo 05 | 6 | 1418.97 |

### 4. ¿Qué variedad trae más dinero?

Freedom, con el 34,8 %. Es venta, no ganancia: no hay costos.

```sql
-- ¿Qué variedad trae más dinero?
select d.nombre as variedad, sum(v.tallos) as tallos, round(sum(v.monto), 2) as monto,
       round(100.0 * sum(v.monto) / (select sum(monto) from fact_ventas), 1) as pct_del_dinero
from fact_ventas v
join dim_variedad d on d.variedad_id = v.variedad_id
group by d.nombre
order by monto desc
```

| variedad | tallos | monto | pct_del_dinero |
| --- | --- | --- | --- |
| Freedom | 2001400 | 654791.79 | 34.8 |
| Explorer | 1174850 | 426042.25 | 22.7 |
| Pink Floyd | 817700 | 242085.14 | 12.9 |
| Mondial | 695750 | 220751.20 | 11.7 |
| Vendela | 642825 | 192852.99 | 10.3 |
| High & Magic | 472100 | 143024.29 | 7.6 |

### 5. ¿Cuántos días pasan entre el pedido y el despacho?

Seis días en promedio, entre 2 y 10, en 4979 pedidos no anulados. **Sale de silver:** gold no tiene tabla de pedidos.
La consulta corrió en Spark; en Athena se usa `date_diff('day', fecha_pedido, fecha_despacho)`, sin probar.

```sql
select count(*) as pedidos, round(avg(datediff(fecha_despacho, fecha_pedido)), 1) as promedio,
       min(datediff(fecha_despacho, fecha_pedido)) as minimo, max(datediff(fecha_despacho, fecha_pedido)) as maximo
from silver_pedidos
where estado <> 'anulado'
```

### 6. ¿Qué clientes están bajando?

Siete. Los otros: 21 estables, 8 suben y 4 nuevos. Periodos: 24-dic-2025 a 23-dic-2026, contra los 12 meses anteriores.

```sql
-- ¿Qué clientes están bajando? (los que más dinero dejaron de comprar, primero)
select c.nombre as cliente, c.pais, r.monto_anterior, r.monto_actual, r.variacion_pct, r.ultima_compra
from resumen_clientes r
join dim_cliente c on c.cliente_id = r.cliente_id
where r.estado = 'baja'
order by r.monto_actual - r.monto_anterior
```

| cliente | pais | monto_anterior | monto_actual | variacion_pct | ultima_compra |
| --- | --- | --- | --- | --- | --- |
| Cliente Demo 32 | Canadá | 24938.87 | 17947.10 | -28.0 | 2026-12-15 |
| Cliente Demo 36 | Canadá | 11159.00 | 4492.27 | -59.7 | 2026-09-16 |
| Cliente Demo 34 | Rusia | 17342.73 | 11132.14 | -35.8 | 2026-12-10 |
| Cliente Demo 24 | Canadá | 7788.70 | 5218.65 | -33.0 | 2026-12-05 |
| Cliente Demo 07 | España | 9284.42 | 6860.69 | -26.1 | 2026-11-30 |
| Cliente Demo 35 | Kazajistán | 6792.62 | 4857.08 | -28.5 | 2026-07-14 |
| Cliente Demo 09 | Kazajistán | 8386.47 | 6514.65 | -22.3 | 2026-12-19 |

### 7. ¿Cuántos tallos se esperan para San Valentín de 2027?

Entre 540 112 y 681 162; el promedio es 603 637. **Son solo 3 temporadas: es una estimación y hay que usar el rango.**

```sql
-- ¿Cuántos tallos de cada variedad se esperan para San Valentín de 2027?
select v.nombre as variedad, p.tallos_minimo, p.tallos_esperados, p.tallos_maximo, p.nota
from proy_san_valentin p
join dim_variedad v on v.variedad_id = p.variedad_id
order by p.tallos_esperados desc
```

| variedad | tallos_minimo | tallos_esperados | tallos_maximo |
| --- | --- | --- | --- |
| Freedom | 245561 | 263656 | 275179 |
| Explorer | 139163 | 152277 | 175887 |
| Pink Floyd | 32767 | 54341 | 69827 |
| Mondial | 33355 | 51985 | 72590 |
| Vendela | 48129 | 49540 | 52347 |
| High & Magic | 16470 | 31838 | 43713 |

```sql
-- ¿Cuántos tallos en total? El rango total sale de sumar cada temporada, no de sumar los mínimos y máximos.
select round(least(sum(segun_2024), sum(segun_2025), sum(segun_2026)))    as tallos_minimo,
       round((sum(segun_2024) + sum(segun_2025) + sum(segun_2026)) / 3)   as tallos_esperados,
       round(greatest(sum(segun_2024), sum(segun_2025), sum(segun_2026))) as tallos_maximo,
       max(temporadas_usadas) as temporadas_usadas
from proy_san_valentin
```

| tallos_minimo | tallos_esperados | tallos_maximo | temporadas_usadas |
| --- | --- | --- | --- |
| 540112 | 603637 | 681162 | 3 |

El rango total no es la suma de los mínimos y máximos de la tabla (daría 515 445 a 689 543), porque el menor de cada
variedad viene de temporadas distintas. Por eso la tabla guarda también las columnas `segun_2024`, `segun_2025` y `segun_2026`.

## 4. Lo que conviene saber de la proyección

2026 llega hasta el 23 de diciembre y 2024 está completo, así que g sale un poco baja. Si los dos años se cortan el 23 de
diciembre, g sería 1.1282 y lo esperado 618 442 (2,5 % más). No se ajustó: se usó la fórmula aprobada.

## 5. Para decidir

1. **¿Cuándo un cliente "sube"?** La regla solo define "baja". Se usó 20 % o más, igual que la baja. Se cambia en `config/negocio.json`.
2. **¿La baja se mide en dinero o en tallos?** Se usó dinero. En tallos, `Cliente Demo 09` dejaría de estar en baja (serían 6).
3. **¿Agregar una tabla de pedidos a gold?** Sin ella, la pregunta 5 sigue dependiendo de silver.

Con la regla escrita, un cliente que vuelve tras más de un año sin comprar saldría como "nuevo". Hoy no pasa: los 4 nuevos
hicieron su primera compra en 2026.

## 6. Pruebas

Suite completa en Docker, en cuatro corridas: 9 de silver (en dos partes), 20 de gold y 27 del resto. **56 de 56 pasan.**
Después de esas corridas no cambió el código.

```text
silver (excel)      4 passed, 5 deselected in 684.57s
silver (no excel)   5 passed, 4 deselected in 833.95s
gold                20 passed in 552.66s
resto               27 passed in 247.85s
```

Repetida con los precios nuevos: 9 de silver, 20 de gold y 35 del resto. **64 de 64 pasan.**

Reglas cubiertas: país con tilde, sin tilde, con espacios y mayúsculas, desconocido y vacío; cliente nuevo, el que dejó de
comprar, los límites exactos del 20 % y de cada periodo; factura anulada; extremos de San Valentín; proyección con números a
mano; y cada motivo por el que el job debe fallar, comprobando que no escribe nada.

## 7. Lo que no se probó

- **Nada de esto corrió en AWS:** ni gold ni la regla de países. En AWS, silver sigue con `Canada` y `Canadá` separados.
- Escribir gold en Iceberg y correr las consultas en Athena.
- El rol de gold. La política se revisó leyendo el archivo; puede faltarle algún permiso que solo se vea al ejecutar.
- `desplegar.sh` se probó con un `aws` simulado, no con el real.
- Si el job se corta mientras escribe, unas tablas quedarían nuevas y otras viejas. Se arregla corriéndolo otra vez.

## 8. Antes de desplegar

1. Crear el rol `floricola-gold-glue`, que solo pueda usar Glue, con `infra/politica-gold.json`. **No** agregarle `AWSGlueServiceRole`:
   ese permiso deja cambiar todo el catálogo, incluido silver.
2. Actualizar la política del rol de silver: ahora también lee `config/`. Sin eso, `bronze-a-silver` fallaría.
3. Publicar y correr silver; después, gold.

Costo esperado: unos $0.06 por corrida de silver (la última costó $0.055). Gold debería costar parecido o menos, sin medir. La base no hace falta.
