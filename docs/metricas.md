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
4. **Dos métricas adicionales** (ver 6 y 7). Los dos cálculos están aprobados y construidos en gold.
5. **157 facturas anuladas contra 154 pedidos anulados.** Se explica así: 3 facturas se anularon a
   propósito para probar el CDC. Comprobado en `bronze/cdc` (carga del 28 de diciembre de 2026): 4 cambios,
   3 de ellos son `UPDATE` de facturas a `anulada`. Las 3 facturas corresponden a pedidos despachados
   (números 5130, 5131 y 5133). En el origen generado hay 154 anuladas; sumando las 3 da 157.
6. **Clientes que están bajando.** Últimos 12 meses contra los 12 anteriores, contados desde la última fecha con
   ventas, no desde hoy. Baja si cae 20 % o más. Sin compras en el periodo anterior es "nuevo", no "baja".
7. **Países.** Se comparan sin tildes, mayúsculas ni espacios sobrantes y se muestran con su nombre oficial: Canadá,
   España, Estados Unidos, Kazajistán, Países Bajos y Rusia. Se aplica en silver. Un país desconocido o vacío no manda al
   cliente a cuarentena, porque arrastraría sus facturas: queda "Por revisar" y se cuenta en la tabla `avisos`.
8. **Las facturas anuladas no son venta.** Se conservan aparte (`fact_anuladas`), para saber cuántas y de qué cliente.
9. **San Valentín:** del 14 de enero al 14 de febrero, ambos incluidos, por fecha de factura.
10. **Proyección de San Valentín.** g = raíz de (tallos vendidos en 2026 / vendidos en 2024), con las ventas de todo el
    año. Cada temporada se lleva a 2027 (2024·g³, 2025·g², 2026·g). Esperado es el promedio; mínimo y máximo, el menor y el
    mayor de los tres. Siempre se muestra el rango y que son solo 3 temporadas.

La lista de países, la ventana de San Valentín, los meses y los umbrales están en `config/negocio.json`.

**Por confirmar** (no lo decía la regla; se eligió lo más parecido a lo aprobado):

- "Sube" es subir 20 % o más, igual que el umbral de baja. Lo demás es "estable".
- La comparación de clientes es en dinero, no en tallos.

## Métricas

| # | Pregunta | Cálculo | De dónde sale |
| --- | --- | --- | --- |
| 1 | Tallos cosechados por variedad y mes | Suma de `tallos_totales`, sin recepciones anuladas; mes de la fecha de recepción | `fact_cosecha` (ERP) |
| 2 | Flor rechazada para exportación, por motivo | Tallos `tallos_nacional` / `tallos_totales`, por motivo de `recepcion_devoluciones` | `fact_cosecha`, `fact_rechazo` |
| 3 | Venta por cliente y país | Suma de `base` de las líneas de facturas emitidas (igual al total: el IVA es 0); fecha de la factura; cliente ya unificado | `fact_ventas`, `dim_cliente` |
| 4 | Variedad que más dinero trae | Suma de `base` de las líneas de facturas emitidas, por variedad ya unificada | `fact_ventas` |
| 5 | Días de despacho | Días entre `fecha_pedido` y `fecha_despacho`, sin pedidos anulados | `pedidos` (silver: gold no tiene tabla de pedidos) |
| 6 | Clientes que están bajando | Compra en los últimos 12 meses frente a los 12 anteriores, por cliente unificado. Baja si cae 20 % o más | `resumen_clientes` |
| 7 | Tallos esperados para San Valentín | Decisión 10. Para el total de la empresa se suman las tres columnas `segun_*`; sumar los mínimos o los máximos daría un rango falso | `proy_san_valentin` |

## Cifras de control (silver en AWS)

- Vendido (facturas emitidas): 5 804 625 tallos. El generador da 5 810 150; los 5 525 de diferencia son las
  3 facturas anuladas en la prueba del CDC (5130: 1 725, 5131: 2 150, 5133: 1 650).
- Exportable cosechado (ERP): 6 162 419 tallos. Sobrante: 357 794, el 5,8 % de lo exportable.
- Total cosechado: 6 495 164 tallos. Rechazado para exportación: 332 745, el 5,1 %.
- Las seis variedades cosechan más de lo que venden (sobrante de 6,0 % a 6,4 % sobre lo vendido).
- Antes del cambio, la cosecha exportable era 3 615 029 tallos, menos de lo vendido.

## Límites

- Los precios son de finca con poscosecha, de una tesis de 2017 actualizada con exportación ([fuentes](investigacion-precios.md)).
  En AWS siguen los precios anteriores: hay que recargar pedidos y facturas.
- En AWS, silver todavía tiene `Canada` y `Canadá` separados: la regla de países está hecha y probada, pero sin desplegar.
- 2026 llega hasta el 23 de diciembre y 2024 está completo: g sale un poco baja.
- Un cliente que vuelve después de más de un año sin comprar saldría como "nuevo". Hoy no hay ninguno así.
- La pregunta 4 mide venta, no ganancia: no hay costos.
- La moneda no está en el esquema; se supone dólares.
- El CDC marca por número de secuencia: un cambio confirmado tarde podría saltarse (deuda conocida).
