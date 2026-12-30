# Fase 3: conciliación en AWS

30 de diciembre de 2026. Región us-east-2. Datos sintéticos. Horas de Ecuador (UTC-5).
El diseño, las reglas y las pruebas están en [fase3-conciliacion.md](fase3-conciliacion.md).

**Resultado: 192 medidas, 0 diferencias sin explicar.** Las 15 medidas con diferencia son las mismas que en la corrida limpia.
La segunda corrida del CDC cargó 0 cambios. La base se encendió una sola vez y quedó apagada.

## 1. Qué se hizo, en orden

| # | Paso | Hora | Resultado |
| --- | --- | --- | --- |
| 1 | Unir `fase3-conciliacion` a `main` (`918e022`) | antes de AWS | Los 6 grupos de pruebas en verde ([corrida](https://github.com/EderCabascango/migracion-floricola-aws/actions/runs/52802845802)) |
| 2 | Crear el rol `floricola-conciliacion-glue` y publicar los dos jobs | antes de encender | Política aplicada igual a la del repositorio. **No hizo falta agregar ningún permiso** |
| 3 | Encender `floricola-db` | 12:32:59 | Disponible a las 12:36:15 |
| 4 | `cdc-a-bronze`, segunda corrida | 12:36:26 | `cambios cargados: 0` |
| 5 | `origen-a-auditoria` | 12:38:06 | 13 tablas y 30 515 cambios |
| 6 | Apagar la base | 12:39:53 | En `stopped` a las 12:44:21 |
| 7 | `conciliacion`, con la base ya apagada | 12:44:39 | `CONCILIADO: ninguna diferencia sin explicar` |
| 8 | Consultar el informe en Athena | después | Igual a la corrida limpia |

Antes de lanzar cada job se comprobó que no tuviera otra corrida viva. Glue no rechazó ninguna.

## 2. Segunda corrida del CDC

Cierra la comprobación pendiente de la fase 2. Se comprobó de tres formas:

- El job escribió `cambios cargados: 0`.
- La marca `control/cdc_ultimo.txt` sigue en 30515.
- La lista de archivos de `bronze/cdc/` es la misma antes y después.

## 3. Copia del origen

    variedades 10
    productos 24
    clientes 46
    motivos_devolucion 5
    cultivos 4
    recepciones 1866
    recepcion_lineas 6678
    lotes 6678
    recepcion_devoluciones 6667
    pedidos 5133
    pedido_lineas 12695
    facturas 5133
    factura_lineas 12695
    cambios 30515

Ocupaba 7.5 MB en `auditoria/origen/`. **Se borró el mismo día, tras la auditoría** (sección 8).

## 4. El informe en Athena

`floricola_auditoria.resumen`:

| Comparación | Medidas | Sin diferencia | Explicadas | Sin explicar |
| --- | --- | --- | --- | --- |
| a. Origen y bronze | 65 | 65 | 0 | 0 |
| b. Cambios del CDC | 4 | 4 | 0 | 0 |
| c. Bronze y silver | 71 | 62 | 9 | 0 |
| d. Silver y gold | 46 | 46 | 0 | 0 |
| e. Excel y ERP | 6 | 0 | 6 | 0 |
| **Total** | **192** | **177** | **15** | **0** |

`floricola_auditoria.detalle`, cada fila con su motivo:

| Comparación | Tabla | Qué cambia | Filas | Sin explicar |
| --- | --- | --- | --- | --- |
| c | clientes | Unificados con otro del mismo ID fiscal | 6 | 0 |
| c | clientes | Nombre del país | 29 | 0 |
| c | variedades | Mal escritas, unificadas con la oficial | 4 | 0 |
| c | pedidos | `cliente_id` reapuntado | 175 | 0 |
| c | facturas | `cliente_id` reapuntado | 175 | 0 |
| c | pedido_lineas | `variedad_id` reapuntado | 779 | 0 |
| c | factura_lineas | `variedad_id` reapuntado | 779 | 0 |
| e | cosecha | Filas repetidas en el Excel | 128 | 0 |
| e | mermas | Filas repetidas en el Excel | 129 | 0 |

**Comparación con la corrida limpia**, hecha con un script y no a ojo:

- Las 15 medidas con diferencia en Athena son iguales a las del reporte local: tabla, medida, origen, destino, diferencia y motivo.
- Las 22 líneas del informe que escribió el job también son iguales.
- No apareció ninguna diferencia nueva. No se cambió `config/conciliacion.json`.

Para repetir la consulta:

    select comparacion, count(*) medidas, count_if(explicada = 'no') sin_explicar
    from floricola_auditoria.resumen group by 1 order by 1

## 5. Corridas y costo

| Job | Corridas | Estado | Duración | DPU-segundos | Costo estimado |
| --- | --- | --- | --- | --- | --- |
| cdc-a-bronze | 1 de 3 | SUCCEEDED | 56 s | 113 | $0.014 |
| origen-a-auditoria | 1 de 3 | SUCCEEDED | 77 s | 154 | $0.019 |
| conciliacion | 1 de 3 | SUCCEEDED | 158 s | 316 | $0.039 |

Glue: $0.07, a $0.44 por DPU-hora. La base estuvo encendida unos 11 minutos: menos de $0.01. Athena leyó 0.3 MB: fracciones de centavo.
**Total estimado: unos $0.08**, con tope de $1. No se revisó la factura.

## 6. Cómo quedó AWS

| Recurso | Estado |
| --- | --- |
| `floricola-db` | `stopped`. **AWS la vuelve a encender sola el 6 de enero de 2027 a las 12:44.** Hay que apagarla otra vez ese día |
| Puertos | No se abrió ninguno. El grupo de seguridad solo permite tráfico entre sus propios miembros |
| Jobs `origen-a-auditoria` y `conciliacion` | Publicados, sin horario. No cuestan mientras no corran |
| `auditoria/` | 0.1 MB: solo las tablas del informe, `resumen` y `detalle` |

Para apagar la base cuando se encienda sola:

    aws rds stop-db-instance --db-instance-identifier floricola-db --region us-east-2 --profile floricola

Apagada no cobra por horas de uso, pero su disco de 20 GB sí consume créditos.

## 7. Lo que no se probó

- **Los errores a propósito, en AWS.** Solo se provocaron en las pruebas de GitHub. En AWS se vio la corrida limpia, no un fallo.
- **Correr dos veces la conciliación en AWS.** Cada job corrió una sola vez.
- **Que el rol no pueda hacer más de lo previsto.** Se comparó la política con la del repositorio; no se intentó, por ejemplo, escribir en silver con ese rol.
- **Quién más de la cuenta puede leer la copia.** No se revisaron los accesos de otros usuarios y roles al bucket.
- **Un cambio confirmado tarde en el CDC, en AWS.** La conciliación lo detecta en las pruebas; el CDC sigue sin corregirlo.
- **La base cambiando mientras se copia.** Nadie la usaba.
- **La factura.** El costo es una estimación.

Siguen pendientes de la fase 3 las consultas SQL avanzadas.

## 8. Borrado de la copia del origen

Aprobado por Wladimir después de auditar `28c7114`. Se borró solo `s3://fuyu-floricola-lake-wladi/auditoria/origen/`, el 30 de
diciembre de 2026 a las 14:48. Antes se listó el contenido: 14 archivos, 7 492 571 bytes, uno por tabla.

| Tabla | Bytes | Tabla | Bytes |
| --- | --- | --- | --- |
| cambios | 3 867 952 | pedidos | 244 386 |
| factura_lineas | 797 674 | recepciones | 91 453 |
| pedido_lineas | 735 132 | clientes | 6 351 |
| lotes | 547 989 | productos | 5 503 |
| recepcion_devoluciones | 496 127 | cultivos | 2 958 |
| recepcion_lineas | 371 293 | variedades | 2 652 |
| facturas | 320 690 | motivos_devolucion | 2 411 |

| Comprobación | Resultado |
| --- | --- |
| Archivos en `auditoria/origen/` | 0 |
| Resto del bucket, sin contar `athena/` | Los mismos 394 archivos, con el mismo tamaño y contenido (ETag) |
| `floricola_auditoria.resumen` en Athena | 192 medidas, 15 con diferencia, 0 sin explicar |
| `floricola_auditoria.detalle` en Athena | 2204 filas, todas con motivo, 0 sin explicar. Igual antes y después |
| Base | Sigue en `stopped` |

- El primer intento no borró nada: `aws s3 rm` rechazó una opción mal escrita. El segundo borró los 14 archivos.
- El bucket no guarda versiones: el borrado no se puede deshacer. La copia se puede generar otra vez con `origen-a-auditoria`.
- **Para repetir la conciliación hay que encender la base** y correr antes ese job.
