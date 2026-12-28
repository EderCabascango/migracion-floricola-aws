# Diccionario de métricas (propuesta, sin aprobar)

Fase 2. Cifras comprobadas en silver el 28 de diciembre de 2026, del 1 de enero de 2024 al 23 de diciembre de 2026.
Datos sintéticos.

| # | Pregunta | Cálculo propuesto | De dónde sale |
| --- | --- | --- | --- |
| 1 | Tallos cosechados por variedad y mes | Suma de `tallos_totales`, sin recepciones anuladas; mes de la fecha de recepción | `recepciones`, `recepcion_lineas` (ERP) |
| 2 | Porcentaje de flor que se pierde y por qué | Tallos rechazados en recepción / tallos recibidos, por motivo | `recepcion_lineas`, `recepcion_devoluciones` |
| 3 | Venta por cliente y país | Suma de `total` de facturas emitidas; fecha de la factura; cliente ya unificado | `facturas`, `clientes` |
| 4 | Variedad que más dinero trae | Suma de `base` de las líneas de facturas emitidas, por variedad ya unificada | `factura_lineas`, `facturas` |
| 5 | Despacho de pedidos | Días entre `fecha_pedido` y `fecha_despacho`, sin pedidos anulados | `pedidos` |

## Decisiones pendientes

1. **Cosecha: ERP o Excel.** ERP: 3 802 208 tallos. Excel: 3 871 562 (69 354 más, 1.8 %, con filas repetidas).
   Excel sin filas repetidas: 3 790 637 (quita también entregas reales). Recomendado: ERP.
2. **"Pérdida".** Los 187 179 tallos rechazados (4.9 %) figuran en `tallos_nacional`, es decir, no son exportables
   pero no consta que se boten. Recomendado: llamarlo "flor rechazada para exportación".
   No hay datos de pérdidas posteriores a la recepción.
3. **"A tiempo".** No existe fecha prometida de entrega, así que no se puede medir puntualidad.
   Los pedidos despachados tardaron entre 2 y 10 días, 6.0 en promedio. Recomendado: reportar los días, sin calificarlos.

## Límites

- La pregunta 4 mide venta, no ganancia: no hay costos.
- La moneda no está en el esquema; se supone dólares.
- Hay 157 facturas anuladas y 154 pedidos anulados. No hay columna que una factura con pedido; la diferencia
  queda sin explicar (se revisa en la fase 3).
