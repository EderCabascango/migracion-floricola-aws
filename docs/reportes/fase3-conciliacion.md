# Fase 3: conciliación del origen al destino

Fecha: 30 de diciembre de 2026. Región us-east-2. Datos sintéticos. **Todo corrió en Docker, en la PC y en GitHub; no se tocó AWS.**

**Resultado:** la corrida limpia compara 192 medidas y no deja ninguna diferencia sin explicar. Los errores puestos a propósito se
detectan todos. El plan de AWS se auditó y se ejecutó el mismo día: el resultado está en
[fase3-conciliacion-aws.md](fase3-conciliacion-aws.md). Este reporte queda como estaba al auditarse.

## 1. Qué hace

Son dos jobs, no uno:

| Job | Qué hace | ¿Base encendida? |
| --- | --- | --- |
| `origen-a-auditoria` | Copia las 13 tablas y `cambios` a `auditoria/origen/`, en una sesión de solo lectura | Sí |
| `conciliacion` | Compara origen, bronze, silver y gold; escribe el informe y falla si queda algo sin explicar | No |

**Por qué dos (aprobado por Wladimir).** El pedido era un job que leyera la base. Se separó por dos motivos:

- Un job conectado a la red de la base sale con una dirección privada y puede no llegar al catálogo de Glue, que Iceberg necesita.
  [AWS lo resuelve](https://repost.aws/knowledge-center/glue-connect-time-out-error) con un punto de acceso o una puerta NAT, que se pagan.
  No se comprobó en esta cuenta.
- La base queda encendida solo mientras se copia. Si la comparación falla, se repite sin volver a encenderla.

### La copia de la base

| Pregunta | Respuesta |
| --- | --- |
| **¿Qué se copia?** | Las 13 tablas completas, tal como están, y 5 columnas de `cambios` (`seq`, `tabla`, `operacion`, `fila_id`, `datos`). Incluye nombre, correo e ID fiscal de los clientes, y precios. Aquí son sintéticos; en una empresa real serían datos personales |
| **¿Dónde queda?** | En el bucket del lake, carpeta `auditoria/origen/<tabla>/`, en Parquet. No se registra en el catálogo: no aparece como tabla en Athena |
| **¿Quién puede leerla?** | De los roles del proyecto, solo `floricola-conciliacion-glue`: las políticas de ingesta, silver y gold no incluyen `auditoria/`. También cualquier usuario o rol de la cuenta con acceso amplio a S3, como un administrador |
| **¿Cuándo se borra?** | **Sola, nunca.** Cada corrida de `origen-a-auditoria` reemplaza la anterior: hay una sola copia, no un historial |

**Propuesta:** borrarla a mano cuando la conciliación quede auditada (paso 8 del plan). Mientras exista, se puede repetir la comparación
sin encender la base. El informe no depende de ella, pero `detalle` sí guarda los dos valores de cada celda distinta. Bronze ya
contiene los mismos datos, así que borrar la copia no los elimina del lake.

No se comprobó en AWS si otros roles o usuarios de la cuenta tienen acceso amplio al bucket.

## 2. Qué compara

| Comparación | Cómo | Diferencia esperada |
| --- | --- | --- |
| a. Origen y bronze | 13 tablas: filas, claves que faltan y que sobran, todas las columnas, sumas de tallos y dinero | 0 |
| b. CDC | Cada `seq` de `cambios` está en bronze, una sola vez y con el mismo contenido | 0 |
| c. Bronze y silver | Lo mismo que en a, más filas y sumas de los 3 Excel | Solo las listadas en la configuración |
| d. Silver y gold | 4 dimensiones y 5 tablas de hechos, fila por fila; tallos, dinero y facturas | 0 |
| e. Excel y ERP | Cosecha y mermas por grupo. Informativo: no hace fallar el job | Filas repetidas del Excel |

- Todo se compara como texto: un centavo o un espacio de más ya es una diferencia.
- Las diferencias esperadas están en [config/conciliacion.json](../../config/conciliacion.json): los 6 clientes y las 4 variedades **por
  su ID**, a qué ID pasan, y los 4 nombres de país. Se calcularon desde el origen, sin mirar silver.
- **También falla si algo previsto no ocurrió:** un cliente que debía unificarse y sigue ahí, o un ID que no se reapuntó.
- Una fila en cuarentena sale como sin explicar. Hoy hay 0.
- El Excel de mermas no trae el largo: se compara por fecha, finca, variedad y motivo, no por largo.
- No se comparan `resumen_clientes`, `proy_san_valentin` ni `dim_fecha`: son cálculos, no copias. Los vigila el propio job de gold.

El informe queda en dos tablas de `floricola_auditoria`: `resumen` (comparación, tabla, medida, origen, destino, diferencia,
explicada, motivo) y `detalle` (cada fila distinta, con su clave, columna, los dos valores y el motivo). Se escriben **antes** de
fallar. La diferencia es siempre destino menos origen.

## 3. Corrida limpia

Repite la historia de AWS con PostgreSQL real: 4 cambios en el CDC, foto con marca 4, 30 511 cambios de precio por el CDC, silver y gold en
Iceberg, copia del origen y conciliación. Solo se muestran las medidas con diferencia:

```text
comparación          tabla                   medida                                              origen        destino  diferencia  expl.  motivo
c. bronze y silver   variedades              filas                                                   10              6          -4  sí     Variedad mal escrita; se unificó con la oficial (4 casos)
c. bronze y silver   variedades              claves del origen que están en el destino               10              6          -4  sí     Variedad mal escrita; se unificó con la oficial (4 casos)
c. bronze y silver   clientes                filas                                                   46             40          -6  sí     Cliente registrado dos veces con el mismo ID fiscal; se unificó (6 casos)
c. bronze y silver   clientes                claves del origen que están en el destino               46             40          -6  sí     Cliente registrado dos veces con el mismo ID fiscal; se unificó (6 casos)
c. bronze y silver   clientes                filas iguales en todas las columnas                     40             11         -29  sí     País escrito con su nombre oficial
c. bronze y silver   pedidos                 filas iguales en todas las columnas                   5133           4958        -175  sí     ID reapuntado al cliente principal (6 casos)
c. bronze y silver   pedido_lineas           filas iguales en todas las columnas                  12695          11916        -779  sí     ID reapuntado a la variedad oficial (4 casos)
c. bronze y silver   facturas                filas iguales en todas las columnas                   5133           4958        -175  sí     ID reapuntado al cliente principal (6 casos)
c. bronze y silver   factura_lineas          filas iguales en todas las columnas                  12695          11916        -779  sí     ID reapuntado a la variedad oficial (4 casos)
e. Excel y ERP       cosecha                 filas                                                 6806           6678        -128  sí     Filas repetidas en el Excel; se conservan y se marcan como posible duplicado
e. Excel y ERP       cosecha                 suma de tallos                                     6624278        6495164     -129114  sí     Filas repetidas en el Excel; se conservan y se marcan como posible duplicado
e. Excel y ERP       cosecha                 grupos iguales                                        6678           6550        -128  sí     Filas repetidas en el Excel; se conservan y se marcan como posible duplicado
e. Excel y ERP       mermas                  filas                                                 6796           6667        -129  sí     Filas repetidas en el Excel; se conservan y se marcan como posible duplicado
e. Excel y ERP       mermas                  suma de tallos                                      339947         332745       -7202  sí     Filas repetidas en el Excel; se conservan y se marcan como posible duplicado
e. Excel y ERP       mermas                  grupos iguales                                        6246           6117        -129  sí     Filas repetidas en el Excel; se conservan y se marcan como posible duplicado
a. origen y bronze: 65 medidas, 65 sin diferencia, 0 explicadas, 0 sin explicar
b. cambios del CDC: 4 medidas, 4 sin diferencia, 0 explicadas, 0 sin explicar
c. bronze y silver: 71 medidas, 62 sin diferencia, 9 explicadas, 0 sin explicar
d. silver y gold: 46 medidas, 46 sin diferencia, 0 explicadas, 0 sin explicar
e. Excel y ERP: 6 medidas, 0 sin diferencia, 6 explicadas, 0 sin explicar
CONCILIADO: ninguna diferencia sin explicar
```

- **175 facturas y 175 pedidos** cambian de ID de cliente. Son los mismos que en la base usan uno de los 6 clientes repetidos.
- **779 líneas** de factura y de pedido cambian de variedad, por las 4 mal escritas.
- **29 de los 40 clientes** cambian el nombre del país. Los otros 11 ya estaban bien escritos (Estados Unidos, Rusia y el que se corrigió a "Canadá" por el CDC).
- **Excel:** 128 filas de más en cosecha y 129 en mermas. Todas son copias idénticas de otra fila. Quitándolas, cada grupo da
  los mismos tallos que el ERP.

## 4. Errores a propósito

Los de la base se hacen con PostgreSQL real, en una copia. Los demás, sobre las tablas de Iceberg. Las cifras son las del informe.

| Error | Dónde | Cómo sale |
| --- | --- | --- |
| Falta una fila (un lote) | bronze | a: filas -1, tallos -10 |
| Sobra una fila (una devolución) | bronze | a: filas +1 |
| Un precio cambia un centavo | base | a: 1 fila distinta, columna `base`, suma -0.01 |
| Se pierde un cambio confirmado tarde | CDC | b: falta el `seq` 30516; a: el correo de ese cliente no coincide |
| Un cambio se carga dos veces | CDC | b: filas +1, clave repetida |
| Un cliente unificado de más | silver | c: filas -7 en vez de -6; el séptimo sale sin explicar, con sus facturas |
| Falta un producto, sobra un motivo, un lote repetido, un centavo | silver | c: cada uno en su tabla |
| Falta una cosecha, sobra un pedido, un centavo menos | gold | d: cada uno en su tabla |
| Algo previsto no ocurrió (cliente sin unificar, ID sin reapuntar, país sin corregir) | silver | c: "previsto sin unificar" y "previsto sin cambiar" |
| Una finca distinta en el Excel | Excel | e: sale sin explicar, y el job **no** falla |

El cambio confirmado tarde es una deuda conocida, y aquí se reproduce de verdad: dos transacciones abiertas a la vez, la primera confirma
después de que corrió el CDC. Una segunda corrida del CDC carga 0 y no lo recupera. **La conciliación lo detecta; no lo corrige.**

## 5. Entorno de pruebas

- El entorno oficial pasó de Spark 4.3 a **Spark 4.1.1 con Iceberg 1.11.0**, las versiones de
  [Glue 6.0](https://docs.aws.amazon.com/glue/latest/dg/migrating-version-60.html). Toda la suite corre ahí.
- `silver.py` y `gold.py` aceptan `--catalogo`, solo para pruebas. En AWS no cambia nada y no hace falta volver a publicarlos.
- Las cifras de control de silver y gold se comprueban también en Iceberg: 5 804 625 tallos, 1 879 547.66 de venta a precio de finca, 4976 facturas.

### Suite completa en GitHub

Rama `fase3-conciliacion`, commit `5db91d0`, [corrida 52799398132](https://github.com/EderCabascango/migracion-floricola-aws/actions/runs/52799398132).
Los seis grupos muestran `pyspark 4.1.1` e `iceberg-spark-runtime-4.1_2.13-1.11.0.jar`. No falló ninguno, así que no hubo que corregir código.

| Grupo | Pruebas | Resultado |
| --- | --- | --- |
| Conciliación limpia | 4 | Pasan. Mismas 192 medidas que en la PC |
| Errores en la base y el CDC | 5 | Pasan |
| Errores en silver y gold | 4 | Pasan. Incluye el cliente unificado de más y lo previsto que no ocurrió |
| Gold | 31 | Pasan |
| Silver | 9 | Pasan |
| Resto | 48 | Pasan |
| **Total** | **101** | **101 pasan**, en unos 6 minutos |

En la PC, Docker se colgó al correr dos grupos a la vez junto con otros contenedores. Desde ahora la suite completa corre en GitHub.

## 6. Plan para AWS

### Rol `floricola-conciliacion-glue`

Política en [infra/politica-conciliacion.json](../../infra/politica-conciliacion.json). Solo lo puede usar Glue. **No** lleva `AWSGlueServiceRole`.

| Permiso | Alcance |
| --- | --- |
| Leer archivos | `scripts`, `config`, `bronze`, `silver`, `gold`, `auditoria` |
| Escribir y borrar archivos | Solo `auditoria/` |
| Catálogo | Lee silver y gold; crea y cambia solo `floricola_auditoria` |
| Base | Solo la conexión que ya existe, `rds-floricola` |
| Red | Crear y borrar la interfaz temporal que Glue necesita. No puede tocar grupos de seguridad ni encender la base |

Que la base sea de solo lectura no lo garantiza el rol, sino la sesión: PostgreSQL rechaza cualquier escritura (hay prueba). El usuario
de la conexión es el mismo de los otros jobs.

### Orden: una sola encendida

| # | Paso | Cómo se sabe que salió bien |
| --- | --- | --- |
| 1 | Crear el rol y publicar: `bash infra/desplegar.sh conciliacion` | Los dos jobs existen. No se ejecuta nada |
| 2 | Encender la base | Estado `available` |
| 3 | `cdc-a-bronze`, segunda corrida | Dice `cambios cargados: 0`. **Si carga algo, parar:** alguien cambió la base y silver quedaría atrasado |
| 4 | `origen-a-auditoria` | 13 tablas con los conteos de bronze y 30 515 cambios |
| 5 | **Apagar la base** | Estado `stopped` |
| 6 | `conciliacion` | `CONCILIADO: ninguna diferencia sin explicar` |
| 7 | Consultar `resumen` y `detalle` en Athena | Lo mismo que en la sección 3 |
| 8 | Con el visto bueno de Wladimir, borrar `auditoria/origen/` | La carpeta queda vacía; las tablas del informe siguen |

La base se apaga en el paso 5, antes de conciliar, y también si fallan los pasos 3 o 4. No se abre ningún puerto.

    aws rds start-db-instance --db-instance-identifier floricola-db --region us-east-2 --profile floricola
    aws rds stop-db-instance --db-instance-identifier floricola-db --region us-east-2 --profile floricola
    aws s3 rm s3://fuyu-floricola-lake-wladi/auditoria/origen/ --recursive --profile floricola      # paso 8

### Costo estimado

| Concepto | Estimación |
| --- | --- |
| `cdc-a-bronze` | $0.02 (70 s la vez anterior) |
| `origen-a-auditoria` | $0.02 (parecido a `erp-a-bronze`: 83 s) |
| `conciliacion` | $0.03 a $0.08 (2 a 5 minutos; nunca ha corrido en AWS) |
| Base encendida unos 20 minutos | $0.01 |
| **Total** | **Unos $0.15** |

Calculado a $0.44 por DPU-hora, como en los reportes anteriores. AWS anunció que Glue 6.0 cuesta 30 % menos, así que puede salir por debajo.
Cada job se corta solo a los 15 minutos ($0.22 como máximo) y no se reintenta. Máximo 3 corridas por job.

## 7. Lo que no se probó

- Nada en AWS: ni los jobs, ni el rol, ni la red. A la política puede faltarle un permiso que solo se vea al ejecutar.
- Iceberg se probó con un catálogo local, no con el de Glue.
- Que los ID de la configuración sean los de AWS. Deberían serlo, porque el generador siempre da los mismos; si no, el job falla y lo muestra.
- La copia del origen lee tabla por tabla. Si alguien cambia la base mientras se copia, saldrían diferencias falsas.
- Una fila borrada en la base (`DELETE`) que llegue por el CDC: el código la contempla, pero no hay prueba propia.
