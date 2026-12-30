# Fase 2: precios nuevos y gold en AWS

Fecha: 29 de diciembre de 2026 (hora local). Región us-east-2. Datos sintéticos. El dinero es **venta a precio de finca**.

**Resultado:** los precios nuevos llegaron a AWS a través del CDC, gold corre en AWS y las 12 consultas del gerente dan en Athena
lo mismo que en local. Gold falló en su primera corrida y se corrigió (sección 3). **Queda una comprobación:** la segunda
corrida del CDC, que debe cargar 0 (sección 5).

## 1. Qué se hizo

| Paso | Resultado |
| --- | --- |
| Permisos | Rol `floricola-gold-glue` creado: lee silver y `config/`, solo escribe en gold. El rol de silver ahora lee `config/` |
| UPDATE de precios | Ejecutado por Wladimir en CloudShell: CONFIRMADO y PUERTO CERRADO |
| CDC | 30 511 cambios cargados; la marca pasó de 4 a 30515 |
| Base | Apagada al terminar el CDC. Ninguna regla de entrada externa |
| `precios.xlsx` | Subido a `fecha_carga=2026-12-30`; la Lambda creó el CSV en 2 segundos, igual al Excel (72 filas) |
| Silver | 16 tablas cuadran |
| Gold | 12 tablas en Iceberg; sus 16 comparaciones con silver dan OK |

Resultado del UPDATE, informado por Wladimir:

    pedido_lineas 12689, factura_lineas 12689, facturas 5133: 30511 cambios, seq de 4 a 30515
    Facturas 5130, 5131 y 5133: anuladas
    CONFIRMADO / PUERTO CERRADO

**Sobre la fecha de `precios.xlsx`:** se usó la fecha UTC, igual que los jobs. En `2026-12-29` está el archivo anterior y el bucket
no guarda versiones: subirlo ahí lo habría borrado.

## 2. Verificación en Athena

| Control | Esperado | Athena |
| --- | --- | --- |
| Cambios cargados por el CDC (registro del job) | 30 511 | 30 511 |
| Tablas de silver que cuadran | 16 | 16 |
| `excel_precios` contra el archivo nuevo | 72 filas iguales | 72 iguales; 0 en común con el archivo anterior |
| Clientes en Canadá | 11 | 11 |
| Tallos vendidos | 5 804 625 | 5 804 625 |
| Venta a precio de finca | 1 879 547.66 | 1 879 547.66 |
| Facturas emitidas / anuladas | 4976 / 157 | 4976 / 157 |
| Facturas 5130, 5131 y 5133 | anuladas | anuladas |
| Clientes: bajan / estables / suben / nuevos | 6 / 21 / 9 / 4 | 6 / 21 / 9 / 4 |
| Pedidos / anulados | 5133 / 154 | 5133 / 154 |
| San Valentín 2027, esperado | 618 442 | 618 442 (560 345 a 698 070) |
| Crecimiento g | 1.1282 | 1.12816 |
| Filas en cuarentena / clientes con país por revisar | 0 / 0 | 0 / 0 |

Las 12 consultas, comparadas celda por celda con la salida local de [fase2-precios.md](fase2-precios.md):

```text
1_cosecha_por_variedad_y_mes   72 filas  IGUAL
2_rechazo_por_motivo            5 filas  IGUAL
3a_venta_por_pais               6 filas  IGUAL
3b_venta_por_cliente           10 filas  IGUAL
3c_anuladas_por_cliente        10 filas  IGUAL
4_venta_por_variedad            6 filas  IGUAL
5_dias_de_despacho              1 filas  IGUAL
6_clientes_que_bajan            6 filas  IGUAL
7a_san_valentin_por_variedad    6 filas  IGUAL
7b_san_valentin_total           1 filas  IGUAL
8_precio_por_mes_y_variedad    72 filas  IGUAL
9_cambio_de_ventas              2 filas  IGUAL
```

## 3. El fallo de gold

La primera corrida falló al calcular la primera tabla. No escribió nada:

    AnalysisException: [UNBOUND_SQL_PARAMETER] Found the unbound parameter: sv_inicio

- **Causa, reproducida en Docker:** Glue 6.0 usa Spark 4.1.1. Con ese Spark, la extensión de Iceberg 1.10 y 1.11 descarta los
  parámetros de `spark.sql(..., args=...)`; sin la extensión, o con Iceberg 1.12, no pasa. Qué versión exacta lleva Glue no se comprobó.
- **Por qué no se vio antes:** las pruebas usan Spark 4.3 con Parquet, sin esa extensión.
- **Arreglo:** `glue/gold.py` pone los valores dentro del SQL. No cambió ninguna regla ni ningún valor.
- **Antes de repetir:** se ensayó con Spark 4.1.1 e Iceberg 1.11 en Docker, con los mismos resultados. La segunda corrida terminó bien.
- **Pruebas nuevas:** una que descarta los parámetros como lo hace esa extensión, y otra que rechaza una fecha de temporada mal escrita.

## 4. Corridas y costo

| Job | Corridas | Estado | Duración | DPU-segundos | Costo estimado |
| --- | --- | --- | --- | --- | --- |
| cdc-a-bronze | 1 de 3 | SUCCEEDED | 70 s | 140 | $0.017 |
| bronze-a-silver | 1 de 3 | SUCCEEDED | 308 s | 617 | $0.075 |
| silver-a-gold | 1 de 3 | FAILED | 61 s | 122 | $0.015 |
| silver-a-gold | 2 de 3 | SUCCEEDED | 115 s | 231 | $0.028 |

Glue: $0.14, a $0.44 por DPU-hora. La base estuvo encendida 34 minutos: cerca de $0.01. Athena leyó 1.2 MB: fracciones de centavo.
**Total estimado: unos $0.15**, con tope de $1. No se revisó la factura.

**Encendido ahora:** nada que cobre por hora de uso. La base está apagada (se sigue pagando su disco) y **AWS la enciende sola el
5 de enero de 2027 a las 22:06, hora local** (dato de ese día; la fecha vigente está en el [reporte de la fase 3](fase3-conciliacion-aws.md)). Para apagarla: `aws rds stop-db-instance --db-instance-identifier floricola-db`.

## 5. Lo que no se probó

- ~~Segunda corrida del CDC (debe cargar 0).~~ **Cerrada el 30 de diciembre de 2026: cargó 0 cambios** ([reporte](fase3-conciliacion-aws.md)).
  Ese día no se pudo: se intentó 4 segundos después de la primera y Glue la rechazó porque todavía no
  la había liberado (`ConcurrentRunsExceededException`). No contó como corrida ni cambió datos. La base ya se estaba apagando;
  repetirla exige encenderla otra vez. Wladimir decidió hacerla al inicio de la fase 3.
- Volver atrás los precios en AWS: solo en el ensayo local.
- La cuarentena de silver con filas malas: solo en Docker. Hoy tiene 0 filas.
- La salida completa del UPDATE no se guardó; se verificó por sus efectos en Athena.

## 6. Pruebas

- **En Docker, tras el arreglo:** gold, 31 passed. Silver (9) y el resto (43) no cambiaron de código desde su última corrida.
- **En GitHub:** la suite completa corre en cada push, en la pestaña [Actions](https://github.com/EderCabascango/migracion-floricola-aws/actions).
