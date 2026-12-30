# Investigación de precios

Fecha: 29 de diciembre de 2026. Regla de Wladimir: ningún valor sin fuente; donde no hay dato, no se simula efecto y se
escribe "sin dato". Los valores viven en `config/precios.json` y los usa `generador/generar.py`.

**Precio = época × factor del año × índice del mes (solo fuera de fiestas) × largo × variedad ÷ normalización × ruido.**

La normalización es el promedio ponderado de largo × variedad en cada época y año, sobre las facturas emitidas. Así el
promedio vendido vuelve a dar el valor de la tesis, que no distingue largo ni variedad.

"Comprobado" quiere decir que se abrió la fuente el 29 de diciembre de 2026 y la cifra está ahí.

## Parámetros

| Parámetro | Valor | Fuente | Año | Tipo | ¿Comprobado? |
| --- | --- | --- | --- | --- | --- |
| San Valentín, USD por tallo | 0,46 | [Tesis UTN][utn], tablas 13 y 22, finca con poscosecha | 2017 | Dato | Sí |
| Día de la Mujer | 0,36 | Igual | 2017 | Dato | Sí |
| Día de la Madre | 0,33 | Igual | 2017 | Dato | Sí |
| Difuntos | 0,30 | Igual | 2017 | Dato | Sí |
| Meses no festivos | 0,25 | Igual | 2017 | Dato | Sí |
| Exportación de rosas en 2017 | 5,26 USD/kg | [Tesis UIDE][uide], tablas 7 y 8: 654,1 millones / 124,3 mil t | 2017 | Cálculo | Sí |
| Exportación de rosas en 2024 | 5,39 USD/kg | [Boletín Situacional de Rosas 2024][boletin], Ministerio de Agricultura: 767 millones / 142 214 t ([misma publicación en FlipHTML5][flip]) | 2024 | Cálculo | Sí |
| Peso por tallo | 60 g | [Igual][boletin] | 2024 | Dato | Sí |
| Exportación FOB por tallo en 2024 (solo para comparar) | 0,32 USD | 5,39 USD/kg × 0,060 kg = 0,324 | 2024 | Cálculo | Sí |
| Factor 2024 | 1,025 | 5,39 / 5,26 | 2024 | Cálculo | Sí |
| Exportación de flores en 2024 | 5,74 USD/kg | [Importaciones Ecuador][impec]: 1 016,0 millones / 177 100 t | 2024 | Cálculo | **Millones sí, toneladas no** (ver abajo) |
| Exportación de flores en 2025 | 5,67 USD/kg | [Importaciones Ecuador][impec]: 1 044,7 millones / 184 100 t | 2025 | Cálculo | Sí, con [Thursd][thursd] (redondeado) |
| Factor 2025 | 1,013 | 1,025 × 5,67 / 5,74 = 1,0125 | 2025 | Cálculo | Sí, salvo las toneladas de 2024 |
| Factor 2026 | 1,013 | No hay dato anual: se mantiene el de 2025 | 2026 | Supuesto | No aplica |
| Índice de abril | 0,99 | [Tesis UIDE][uide], tablas 7 y 8 (Expoflores) | 2015-2018 | Cálculo | Sí |
| Índice de mayo (desde el 11) | 1,07 | Igual | 2015-2018 | Cálculo | Sí |
| Índice de junio | 1,05 | Igual | 2015-2018 | Cálculo | Sí |
| Índice de julio | 0,99 | Igual | 2015-2018 | Cálculo | Sí |
| Índice de agosto | 1,04 | Igual | 2015-2018 | Cálculo | Sí |
| Índice de septiembre | 0,94 | Igual | 2015-2018 | Cálculo | Sí |
| Índice de octubre (hasta el 19) | 1,04 | Igual | 2015-2018 | Cálculo | Sí |
| Índice de noviembre (desde el 3) | 1,00 | Igual | 2015-2018 | Cálculo | Sí |
| Índice de diciembre | 0,99 | Igual | 2015-2018 | Cálculo | Sí |
| Enero hasta el 13 y marzo desde el 9 | 1,00 | Sin índice propio: el mes mezcla fiesta y no fiesta | - | Supuesto | No aplica |
| Ventana de San Valentín | 14 ene a 14 feb | Decisión de Wladimir (`config/negocio.json`) | - | Decisión | No aplica |
| Ventana del Día de la Mujer | 15 feb a 8 mar | Calendario | - | Supuesto | No aplica |
| Ventana del Día de la Madre | 20 abr a 10 may | Calendario | - | Supuesto | No aplica |
| Ventana de Difuntos | 20 oct a 2 nov | Calendario | - | Supuesto | No aplica |
| Largo 40 cm | 0,62 | [RAD Flores][rad], Freedom, punto medio 0,20 / 0,325 | Lista vista en 2026 | Cálculo | Sí |
| Largo 50 cm | 0,80 | Igual: 0,26 / 0,325 | Lista vista en 2026 | Cálculo | Sí |
| Largo 60 cm | 1,00 | Igual: es la referencia (0,20 a 0,45) | Lista vista en 2026 | Cálculo | Sí |
| Largo 70 cm | 1,31 | Igual: 0,425 / 0,325 | Lista vista en 2026 | Cálculo | Sí |
| Freedom | 1,00 | Referencia | - | Cálculo | No aplica |
| Explorer | 1,11 | Promedio de [Flora Market][flora] (1,12) y [revista ISTVR][istvr], tabla 8 (1,09) | 2026 y 2025 | Cálculo | Sí |
| Mondial | 1,06 | Promedio de [Flora Market][flora] (1,07) y [revista ISTVR][istvr], tabla 8 (1,04) | 2026 y 2025 | Cálculo | Sí |
| Pink Floyd | 1,01 | Solo [Flora Market][flora] | 2026 | Cálculo | Sí: de 1,00 a 1,01 según cómo se promedie |
| Vendela | 1,00 | **sin dato** | - | Sin efecto | No aplica |
| High & Magic | 1,00 | **sin dato** | - | Sin efecto | No aplica |
| Variación por venta | ±6 % | Ninguna: es ruido de simulación, no un dato | - | Supuesto | No aplica |

**Índice mensual, cómo se calcula:** USD/kg de cada mes = suma de 2015-2018 en valor / suma en toneladas. Se divide para el
promedio de abril, junio, julio, agosto, septiembre, noviembre y diciembre. Mayo y octubre quedan fuera de esa base; si se
incluyen, todos los índices bajan un 1,2 %.

**Lo que no se pudo abrir:** la página de Importaciones Ecuador pide una verificación contra programas automáticos, así que se
comprobó por otras vías. Los 1 016 millones de 2024 están en el [Panorama Agroestadístico de enero de 2025][pan] del ministerio;
ahí la fila dice "Rosas", pero el boletín y el panorama de 2026 dan 767 para rosas, así que la cifra corresponde a todas las
flores (es una deducción). Para 2025, [Thursd][thursd] publica 1 045 millones y 184 000 t, casi lo mismo. **Las 177 100 t de 2024
no se encontraron en ninguna fuente abierta.** Su efecto es pequeño: sin ese dato, el factor de 2025 quedaría en 1,025 en vez de 1,013.

## Sin efecto en el precio, por falta de dato de finca

| Tema | Qué se hizo |
| --- | --- |
| Rojas frente a colores | sin dato: no se simula |
| Recargo de EE. UU. | sin dato: se quitó del precio la rebaja del 3 % que tenía el generador desde el 7 de agosto de 2025 |
| Sobreoferta de 2026 | sin dato: no se simula |
| Descuento por cliente | sin dato: no se simula |
| Inflación | Se documenta, no se aplica: ya está en el nivel de exportación. Anual: 0,53 % en diciembre de 2024 ([Primicias][infl], leído solo en el resumen del buscador); 1,91 % en diciembre de 2025 y 2,00 % en noviembre de 2026 ([boletín del INEC][inec]). No se consultó 2018-2023 |

El recargo sigue influyendo en el **volumen**: desde esa fecha los clientes de EE. UU. compran algo menos. Ya estaba así y no
se tocó, porque este cambio es solo de precios.

## Resultado

Precio promedio ponderado, facturas emitidas, frente a la tesis × factor del año. Todo queda dentro de ±3 %:

| Época | 2024 | Esperado | 2025 | Esperado | 2026 | Esperado |
| --- | --- | --- | --- | --- | --- | --- |
| San Valentín | 0,4716 | 0,4715 | 0,4661 | 0,4660 | 0,4663 | 0,4660 |
| Día de la Mujer | 0,3686 | 0,3690 | 0,3635 | 0,3647 | 0,3639 | 0,3647 |
| Día de la Madre | 0,3382 | 0,3382 | 0,3333 | 0,3343 | 0,3345 | 0,3343 |
| Difuntos | 0,3109 | 0,3075 | 0,3041 | 0,3039 | 0,3037 | 0,3039 |
| No festivo | 0,2578 | 0,2562 | 0,2553 | 0,2532 | 0,2558 | 0,2532 |

- **Promedio anual:** 0,319 en 2024, 0,327 en 2025 y 0,324 en 2026. Frente a unos 0,32 USD de exportación FOB nacional en 2024,
  coincide, y no se forzó. Ojo: se compara un precio FOB con uno de finca. La
  coincidencia se debe en parte a que esta finca vende más en San Valentín que el país.
- **Venta total del generador, a precio de finca:** de 2 063 617 a 1 880 921 USD (−8,9 %).
- **Lo que no es precio no cambió:** se compararon las 13 tablas y los 7 Excel, antes y después. Solo difieren `precio_tallo`,
  `precio_unitario`, `base`, `subtotal`, `total` y el precio de la lista de Excel.

## Límites

- **La tesis es de 2017 y de pequeños productores.** Identificó 121 y tomó datos de 104 (86 %). Una finca mediana puede vender a otro precio.
- **El nivel se actualizó con exportación**, no con precios de finca: supone que los dos se movieron igual.
- **Es precio de venta local.** La misma tabla 13 trae otra columna, "Exportadores FOB": 0,62, 0,47, 0,52, 0,36 y 0,27. Los
  clientes simulados son de exportación, así que la venta en dinero puede quedar por debajo de lo que facturaría un exportador.
- **Largo y variedad vienen de listas de venta**, no de finca. Solo se usan sus proporciones. Son páginas que cambian con el tiempo.
- **Volumen:** enero concentra 18 % de los tallos contra 8 % nacional (2015-2018, [tesis UIDE][uide], tabla 8). El promedio
  anual de precio sale más alto que con una distribución como la del país.

[utn]: https://repositorio.utn.edu.ec/bitstream/123456789/8903/1/03%20AGN%20049%20TRABAJO%20DE%20GRADO%20.pdf
[uide]: https://repositorio.uide.edu.ec/bitstream/37000/3834/1/T-UIDE-2210.pdf
[rad]: https://www.radflowers.com/propuesta/
[flora]: https://flora.market/es/roses//EC
[istvr]: https://revista.istvr.edu.ec/wp-content/uploads/2025/03/ANALISIS-DE-LAS-BARRERAS-NO-ARANCELARIAS-EN-LA-EXPORTACION-DE-FLORES-ECUATORIANAS.pdf
[boletin]: https://sipa.agricultura.gob.ec/boletines/situacionales/2024/boletin_situacional_rosas_2024.pdf
[flip]: https://fliphtml5.com/ijia/bkqu/Bolet%C3%ADn_Situacional_Rosas_2024/
[impec]: https://www.importacionesecuador.com.ec/articulos/exportacion-de-flores-de-ecuador
[pan]: https://sipa.agricultura.gob.ec/boletines/panorama_agroestadistico/2025/panorama_agroestadistico_enero.pdf
[thursd]: https://thursd.com/articles/ecuadorian-roses
[infl]: https://www.primicias.ec/economia/inflacion-mensual-diciembre2025-precios-productos-canasta-113322/
[inec]: https://www.ecuadorencifras.gob.ec/documentos/web-inec/Inflacion/2026/noviembre/BOLETIN_TECNICO_IPC_2026_11.pdf
