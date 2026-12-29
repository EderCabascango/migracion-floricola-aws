# Diccionario de métricas

Fase 2. Datos sintéticos.

Las cifras de abajo salen de silver en AWS, consultadas en Athena el 29 de diciembre de 2026
([reporte](reportes/fase2-datos-aws.md)).

## Decisiones aprobadas

1. **Cosecha: manda el ERP.** El Excel solo sirve para comparar.
2. **"Rechazada para exportación", nunca "perdida".** Los tallos figuran en `tallos_nacional`: no son
   exportables, pero no consta que se boten. No hay datos de pérdidas posteriores a la recepción.
3. **Días entre pedido y despacho.** Se muestran los días, sin calificar si es tarde. No existe fecha
   prometida, así que no se mide puntualidad.
4. **Dos métricas adicionales** (ver 6 y 7). No se construyen en esta fase. El cálculo de la 6 está aprobado;
   el de la 7 sigue como propuesta.
5. **157 facturas anuladas contra 154 pedidos anulados.** Se explica así: 3 facturas se anularon a
   propósito para probar el CDC. Comprobado en `bronze/cdc` (carga del 28 de diciembre de 2026): 4 cambios,
   3 de ellos son `UPDATE` de facturas a `anulada`. Las 3 facturas corresponden a pedidos despachados
   (números 5130, 5131 y 5133). En el origen generado hay 154 anuladas; sumando las 3 da 157.
6. **Clientes que están bajando: umbral del 20 %.** Se comparan los últimos 12 meses con los 12 anteriores.

## Métricas

| # | Pregunta | Cálculo | De dónde sale |
| --- | --- | --- | --- |
| 1 | Tallos cosechados por variedad y mes | Suma de `tallos_totales`, sin recepciones anuladas; mes de la fecha de recepción | `recepciones`, `recepcion_lineas` (ERP) |
| 2 | Flor rechazada para exportación, por motivo | Tallos `tallos_nacional` / `tallos_totales`, por motivo de `recepcion_devoluciones` | `recepcion_lineas`, `recepcion_devoluciones` |
| 3 | Venta por cliente y país | Suma de `total` de facturas emitidas; fecha de la factura; cliente ya unificado | `facturas`, `clientes` |
| 4 | Variedad que más dinero trae | Suma de `base` de las líneas de facturas emitidas, por variedad ya unificada | `factura_lineas`, `facturas` |
| 5 | Días de despacho | Días entre `fecha_pedido` y `fecha_despacho`, sin pedidos anulados | `pedidos` |
| 6 | Clientes que están bajando | Compra en los últimos 12 meses frente a los 12 anteriores, por cliente unificado. Se marca "bajando" si cae 20 % o más (umbral aprobado) | `facturas`, `clientes` |
| 7 | Tallos esperados para San Valentín | Propuesta: promedio de los tallos vendidos en la ventana de San Valentín (de 3 semanas antes al 14 de febrero) de cada temporada, ajustado por la tendencia de crecimiento de cada año. Con solo 3 temporadas (2024, 2025, 2026) el resultado es una estimación | `factura_lineas`, `facturas` |

## Cifras de control (silver en AWS)

- Vendido (facturas emitidas): 5 804 625 tallos. El generador da 5 810 150; los 5 525 de diferencia son las
  3 facturas anuladas en la prueba del CDC (5130: 1 725, 5131: 2 150, 5133: 1 650).
- Exportable cosechado (ERP): 6 162 419 tallos. Sobrante: 357 794, el 5,8 % de lo exportable.
- Total cosechado: 6 495 164 tallos. Rechazado para exportación: 332 745, el 5,1 %.
- Las seis variedades cosechan más de lo que venden (sobrante de 6,0 % a 6,4 % sobre lo vendido).
- Antes del cambio, la cosecha exportable era 3 615 029 tallos, menos de lo vendido.

## Límites

- País sin unificar: silver tiene 10 clientes en `Canada` y 1 en `Canadá`. La pregunta 3 los mostraría como dos
  países. Falta que Wladimir decida la regla.
- La pregunta 4 mide venta, no ganancia: no hay costos.
- La moneda no está en el esquema; se supone dólares.
- El CDC marca por número de secuencia: un cambio confirmado tarde podría saltarse (deuda conocida).
