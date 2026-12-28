# Fase 1: silver en AWS

Fecha: 28 de diciembre de 2026. Región us-east-2. Datos sintéticos.

**Resultado:** silver corrió en AWS con Iceberg y las 16 tablas cuadran. Los valores esperados coinciden.

## 1. Resultado del job

Job `bronze-a-silver`: Glue 6.0, G.1X, 2 workers, timeout 15 min, sin reintentos, `--datalake-formats iceberg`.

| Corrida | Estado | Duración | DPU-segundos | Costo estimado |
| --- | --- | --- | --- | --- |
| 1 | FAILED | 19 s | 38 | hasta $0.015 (cobro mínimo de 1 minuto) |
| 2 | SUCCEEDED | 235 s | 471 | $0.058 |

Corridas usadas: 2 de 3. Total estimado: unos **$0.07** de créditos, a $0.44 por DPU-hora. No se revisó la factura.
Athena leyó 4316 bytes; su costo y el de S3 (2.5 MB en `silver/`) son de fracciones de centavo.

**Falla de la corrida 1:**

    LAUNCH ERROR | Error downloading from S3 for bucket: fuyu-floricola-lake-wladi, key: scripts/silver.py
    AccessDeniedException ... AWSGlueServiceRole-floricola ... is not authorized to perform: s3:GetObject

El rol solo tenía la política administrada `AWSGlueServiceRole`, que no da acceso a los objetos del lake.
Con aprobación de Wladimir se le añadió la política en línea `silver-lake` ([infra/politica-silver.json](../../infra/politica-silver.json)):
lee `scripts/` y `bronze/`, y lee, escribe y borra solo en `silver/`.

**Cómo se apaga:** el job no cobra mientras no corre. Para quitar el permiso:

    aws iam delete-role-policy --role-name AWSGlueServiceRole-floricola --policy-name silver-lake --profile floricola

## 2. Consultas en Athena

Base `floricola_silver`; resultados en `s3://fuyu-floricola-lake-wladi/athena/`. Las 20 tablas del catálogo son Iceberg
(las 16 del contrato más `calidad`, `cuarentena`, `mapa_clientes` y `mapa_variedades`).
La consulta g) es adicional: cuenta cada tabla directamente, sin confiar en lo que el propio job anotó en `calidad`.
En a) y e) se omite la columna `_procesado_en`.

```text
a) select * from calidad order by tabla
tabla                   leidas  validas  cuarentena  unificadas  cuadra
clientes                46      40       0           6           true
cultivos                4       4        0           0           true
excel_cosecha           5727    5727     0           0           true
excel_mermas            5708    5708     0           0           true
excel_precios           73      73       0           0           true
factura_lineas          12695   12695    0           0           true
facturas                5133    5133     0           0           true
lotes                   5612    5612     0           0           true
motivos_devolucion      5       5        0           0           true
pedido_lineas           12695   12695    0           0           true
pedidos                 5133    5133     0           0           true
productos               24      24       0           0           true
recepcion_devoluciones  5594    5594     0           0           true
recepcion_lineas        5612    5612     0           0           true
recepciones             1866    1866     0           0           true
variedades              10      6        0           4           true
(16 filas)

b) select tabla, motivo, count(*) from cuarentena group by 1,2
tabla  motivo  _col2
(0 filas)

c) select posible_duplicado, count(*) from excel_cosecha group by 1
posible_duplicado  _col1
true               240
false              5487
(2 filas)

d) select estado, count(*) from facturas group by 1
estado   _col1
emitida  4976
anulada  157
(2 filas)

e) select * from mapa_variedades
original                              principal                             escrito    oficial
6b65a6a4-8b81-48f6-b38a-088ca65ed389  23b8c1e9-3924-46de-beb1-3b9046685257  Fredom     Freedom
47378190-96da-4dac-b2ff-5d2a386ecbe0  bd9c66b3-ad3c-4d6d-9a3d-1fa7bc8960a9  EXPLORER   Explorer
c241330b-01a9-471f-9e8a-774bcf36d58b  972a8469-1641-4f82-8b9d-2434e465e150  vendela    Vendela
6c307511-b2b9-437a-a8df-6ec4ce4a2bbd  17fc695a-07a0-4a6e-8822-e8f36c031199  Mondal     Mondial
(4 filas)

f) select count(*) from clientes where pais = 'Canadá'
_col0
1
(1 filas)

g) conteo directo de las 16 tablas contra calidad.validas
tabla                   en_athena  validas  igual
clientes                40         40       true
cultivos                4          4        true
excel_cosecha           5727       5727     true
excel_mermas            5708       5708     true
excel_precios           73         73       true
factura_lineas          12695      12695    true
facturas                5133       5133     true
lotes                   5612       5612     true
motivos_devolucion      5          5        true
pedido_lineas           12695      12695    true
pedidos                 5133       5133     true
productos               24         24       true
recepcion_devoluciones  5594       5594     true
recepcion_lineas        5612       5612     true
recepciones             1866       1866     true
variedades              6          6        true
(16 filas)

Bytes leidos en total: 4316
```

## 3. Diferencias contra lo esperado

Ninguna. `clientes` 46/40/6, `variedades` 10/6/4, los conteos de pedidos, facturas, líneas y Excel coinciden,
`cuarentena` está vacía y `cuadra` es `true` en las 16 tablas.

Sin valor esperado definido, para revisión de Wladimir: 240 filas de `excel_cosecha` marcadas como posible duplicado,
157 facturas anuladas y 1 cliente de Canadá.

## 4. Archivos cambiados

| Archivo | Por qué | Commit |
| --- | --- | --- |
| Todo el proyecto | Primer commit del repositorio | `003ad78` |
| `infra/politica-silver.json` | Permiso que faltaba al rol de silver | `f4bf334` |
| `tests/test_politica.py` | Comprueba que la política solo escriba en `silver/` | `f4bf334` |
| `README.md` y este reporte | Estado de la fase 1 | commit de este reporte |

No se cambió `glue/silver.py` ni ninguna regla de negocio. El repositorio no se subió a GitHub.

## 5. Lo que no se probó

- Las pruebas de silver (`tests/test_silver.py`): el equipo tiene Java 25, no Java 17. Sí pasaron las de la Lambda y la política (4).
- Una segunda corrida sobre tablas Iceberg ya creadas (`createOrReplace` sobre una tabla existente).
- La cuarentena en AWS con filas malas: con estos datos quedó vacía.
- La opción `--duplicados apartar` en AWS.
- Que el cliente de Canadá venga del CDC: la consulta f) lo encuentra en silver, pero no se comparó contra bronze.
- `desplegar.sh` al actualizar un job existente (aquí lo creó). Los jobs de bronze y CDC no se publicaron.

## Para tener presente

- `floricola-db` sigue apagada, pero AWS la vuelve a encender sola el **4 de enero de 2027 hacia las 14:13** (hora local).
  Desde entonces consume créditos hasta que se apague de nuevo.
- Los jobs de bronze y CDC usan `AWSGluePowerUserRole`, que tiene `AmazonS3FullAccess`: acceso a todos los buckets.
