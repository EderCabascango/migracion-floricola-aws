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
   ventas, no desde hoy. Se mide en **tallos**: baja si cae 20 % o más, sube si crece 20 % o más, lo demás es "estable". Sin
   compras en el periodo anterior es "nuevo", no "baja". El dinero va al lado, solo como información.
7. **Países.** Se comparan sin tildes, mayúsculas ni espacios sobrantes y se muestran con su nombre oficial: Canadá,
   España, Estados Unidos, Kazajistán, Países Bajos y Rusia. Se aplica en silver. Un país desconocido o vacío no manda al
   cliente a cuarentena, porque arrastraría sus facturas: queda "Por revisar" y se cuenta en la tabla `avisos`.
8. **Las facturas anuladas no son venta.** Se conservan aparte (`fact_anuladas`), para saber cuántas y de qué cliente.
9. **San Valentín:** del 14 de enero al 14 de febrero, ambos incluidos, por fecha de factura.
10. **Proyección de San Valentín.** Usa las tres últimas temporadas completas y proyecta la siguiente (hoy: 2024, 2025 y 2026
    para 2027). g = raíz de (tallos del tercer año / tallos del primero), los dos desde enero hasta el mismo mes y día: el de
    la última venta. Cada temporada se lleva a la siguiente (primera·g³, segunda·g², tercera·g). Esperado es el promedio; mínimo
    y máximo, el menor y el mayor de los tres. Una temporada que no ha terminado no cuenta; sin tres completas no se proyecta. Siempre se muestra el rango y que son solo 3 temporadas.

La lista de países, la ventana de San Valentín, los meses y los umbrales están en `config/negocio.json`.

En los reportes, el dinero se llama **"venta a precio de finca"**: no es el precio de exportación.

## Métricas

| # | Pregunta | Cálculo | De dónde sale |
| --- | --- | --- | --- |
| 1 | Tallos cosechados por variedad y mes | Suma de `tallos_totales`, sin recepciones anuladas; mes de la fecha de recepción | `fact_cosecha` (ERP) |
| 2 | Flor rechazada para exportación, por motivo | Tallos `tallos_nacional` / `tallos_totales`, por motivo de `recepcion_devoluciones` | `fact_cosecha`, `fact_rechazo` |
| 3 | Venta a precio de finca por cliente y país | Suma de `base` de las líneas de facturas emitidas (igual al total: el IVA es 0); fecha de la factura; cliente ya unificado | `fact_ventas`, `dim_cliente` |
| 4 | Variedad que más dinero trae | Suma de `base` de las líneas de facturas emitidas, por variedad ya unificada | `fact_ventas` |
| 5 | Días de despacho | Días entre `fecha_pedido` y `fecha_despacho`, sin pedidos anulados | `fact_pedidos` |
| 6 | Clientes que están bajando | Tallos comprados en los últimos 12 meses frente a los 12 anteriores, por cliente unificado. Baja si cae 20 % o más | `resumen_clientes` |
| 7 | Tallos esperados para San Valentín | Decisión 10. Para el total de la empresa se suman las tres columnas `segun_*`; sumar los mínimos o los máximos daría un rango falso | `proy_san_valentin` |
| 8 | Precio promedio por tallo, por mes y variedad | Suma de `base` / suma de tallos (pesa más lo que más se vende) | `fact_ventas` |
| 9 | Cambio de ventas entre años: ¿tallos o precio? | Tallos: diferencia de tallos al precio promedio del año anterior. Precio: mismo producto, mes y temporada a otro precio. Mezcla: lo que queda, por vender en otra época u otros productos. Periodos iguales | `fact_ventas` |
| 10 | Los 3 mejores clientes de cada año | Los 3 clientes con más venta. Venta = suma de `base` de las líneas de facturas emitidas, a precio de finca; año de la factura; cliente ya unificado. Ver el corte de 2026 en [Límites](#límites) | `fact_ventas`, `dim_cliente` |

## Cifras de control (silver en AWS)

- Vendido (facturas emitidas): 5 804 625 tallos. El generador da 5 810 150; los 5 525 de diferencia son las
  3 facturas anuladas en la prueba del CDC (5130: 1 725, 5131: 2 150, 5133: 1 650).
- Exportable cosechado (ERP): 6 162 419 tallos. Sobrante: 357 794, el 5,8 % de lo exportable.
- Total cosechado: 6 495 164 tallos. Rechazado para exportación: 332 745, el 5,1 %.
- Las seis variedades cosechan más de lo que venden (sobrante de 6,0 % a 6,4 % sobre lo vendido).
- Antes del cambio, la cosecha exportable era 3 615 029 tallos, menos de lo vendido.

## Límites

- Los precios son de finca con poscosecha, de una tesis de 2017 actualizada con exportación ([fuentes](investigacion-precios.md)).
  Ya están en AWS ([reporte](reportes/fase2-gold-aws.md)).
- Un cliente que vuelve después de más de un año sin comprar saldría como "nuevo". Hoy no hay ninguno así.
- La pregunta 4 mide venta, no ganancia: no hay costos.
- **2026 no está completo.** Las ventas van del 2024-01-01 al 2026-12-23 (`min(fecha)` y `max(fecha)` de `fact_ventas` en Athena,
  30 de diciembre de 2026). 2024 y 2025 están completos; a 2026 le faltan los últimos 8 días. En la pregunta 10, el orden de los
  clientes dentro de cada año es válido, pero para comparar montos entre años hay que usar el mismo corte de fechas.
- La moneda no está en el esquema; se supone dólares.
- El CDC marca por número de secuencia: un cambio confirmado tarde podría saltarse (deuda conocida).
