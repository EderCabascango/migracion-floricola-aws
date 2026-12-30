# Fase 2: gold corregido y plan para llevar los precios a AWS

Fecha: 29 de diciembre de 2026. Datos sintéticos. Todo corrió en local y en Docker; **no se tocó AWS**.
En este reporte el dinero es **venta a precio de finca**, no precio de exportación.

**Resultado:** todas las cifras de control coinciden. El cambio de precios está escrito y ensayado con PostgreSQL 18: genera
30 511 cambios, no toca nada más que precios y se puede deshacer. Espera aprobación para ejecutarse en AWS.

## 1. Fuentes de precios que faltaban

| Dato | ¿Comprobado? | Dónde |
| --- | --- | --- |
| Rosas 2024: 767 millones, 142 214 t, 60 g por tallo → 5,39 USD/kg y 0,32 USD por tallo | Sí | [Boletín del Ministerio de Agricultura](https://sipa.agricultura.gob.ec/boletines/situacionales/2024/boletin_situacional_rosas_2024.pdf); la versión de FlipHTML5 también abre |
| Flores 2025: 1 044,7 millones, 184 100 t → 5,67 | Sí, redondeado | [Thursd](https://thursd.com/articles/ecuadorian-roses): 1 045 millones y 184 000 t |
| Flores 2024: 1 016,0 millones | Sí, con una deducción | [Panorama Agroestadístico](https://sipa.agricultura.gob.ec/boletines/panorama_agroestadistico/2025/panorama_agroestadistico_enero.pdf); la fila dice "Rosas", pero corresponde a todas las flores |
| Flores 2024: 177 100 t | **No** | La página de Importaciones Ecuador bloquea programas automáticos y no se halló otra fuente |

Detalle en [investigacion-precios.md](../investigacion-precios.md). Ningún precio cambió por esto.

## 2. Gold

| Cambio | Control | Obtenido |
| --- | --- | --- |
| Clientes medidos en tallos | 6 bajan, 21 estables, 9 suben, 4 nuevos | Igual |
| g con el mismo corte en ambos años (1 de enero a 23 de diciembre) | ≈ 1.1282 | 1.12816 |
| San Valentín 2027, esperado | ≈ 618 442 | 618 442 |
| San Valentín 2027, rango | ≈ 560 345 a 698 070 | 560 345 a 698 070 |
| `fact_pedidos` | 5133 pedidos, 154 anulados, 6.0 días | Igual (mínimo 2, máximo 10) |
| Vendido | 5 804 625 tallos | Igual |

- **Sin años fijos:** la proyección toma las tres últimas temporadas completas. Hay pruebas de que una temporada sin terminar no
  cuenta, de que una nueva desplaza a la más antigua y de que sin tres completas no se da ninguna cifra.
- **`fact_pedidos`** se compara con silver en pedidos, anulados y suma de días; el job falla si no cuadra.
- Las columnas de la proyección ahora son `tallos_1..3` y `segun_1..3`, cada una con su año.

### Clientes que bajan (en tallos)

| Cliente | Antes | Ahora | Cambio | Venta a precio de finca, antes → ahora |
| --- | --- | --- | --- | --- |
| Demo 32 | 75 025 | 53 075 | -29.3 % | 24 938.87 → 17 947.10 |
| Demo 36 | 34 125 | 14 150 | -58.5 % | 11 159.00 → 4 492.27 |
| Demo 34 | 49 625 | 35 350 | -28.8 % | 17 342.73 → 11 132.14 |
| Demo 07 | 27 925 | 19 075 | -31.7 % | 9 284.42 → 6 860.69 |
| Demo 35 | 17 100 | 11 975 | -30.0 % | 6 792.62 → 4 857.08 |
| Demo 24 | 20 775 | 15 750 | -24.2 % | 7 788.70 → 5 218.65 |

### ¿El cambio de ventas viene de tallos o de precio?

Cada año se corta el 23 de diciembre, para comparar lo mismo.

| Año | Antes | Ahora | Cambio | Por tallos | Por precio | Por mezcla |
| --- | --- | --- | --- | --- | --- | --- |
| 2025 | 536 176.27 | 634 377.25 | +98 200.98 | +82 472.01 | -10 915.63 | +26 644.61 |
| 2026 | 634 377.25 | 689 528.34 | +55 151.09 | +65 389.38 | +1 891.18 | -12 129.47 |

**Casi todo viene de vender más tallos.** "Por precio" compara el mismo producto, mes y temporada. "Por mezcla" es lo que queda:
vender más o menos en épocas caras, o productos distintos. Se separó porque, sin eso, parecería que subieron los precios en 2025
cuando en realidad se vendió más en San Valentín.

La otra consulta nueva es `8_precio_por_mes_y_variedad.sql`. Ejemplo, enero de 2026: Freedom 0.4273, Explorer 0.4545, Vendela 0.3847.

## 3. Plan para AWS (sin ejecutar)

### Qué cambia

| Tabla | Columnas | Filas |
| --- | --- | --- |
| pedido_lineas | precio_tallo | 12 689 |
| factura_lineas | precio_unitario, base | 12 689 |
| facturas | subtotal, total | 5 133 |
| **Total de cambios en el CDC** | | **30 511** |

Hay 6 líneas en cada tabla que conservan su precio y no generan cambio. `pedido_lineas` no tenía trigger: el script lo agrega
antes del UPDATE, en la misma transacción.

### El script (`sql/actualizar_precios.py`)

Una sola transacción. Confirma solo si:

1. la base tiene exactamente los precios de partida (si alguien los cambió, se detiene);
2. no cambió ninguna columna que no sea de precio, ni el número de filas de las otras tablas;
3. las facturas 5130, 5131 y 5133 siguen anuladas;
4. cada factura suma lo mismo que sus líneas;
5. el CDC registró exactamente un cambio por fila.

### Orden de pasos

| # | Paso | Quién |
| --- | --- | --- |
| 1 | Aprobar: encender la base, crear el rol de gold, y dar lectura de `config/` al rol de silver | Wladimir |
| 2 | Armar el zip con `sql/paquete_precios.py` (sin claves) y subirlo a S3 | Claude |
| 3 | Encender la base | Claude |
| 4 | Correr `recargar_cloudshell.sh` en CloudShell con el paquete de precios. Esperado: `CONFIRMADO. 30511 cambios` y `PUERTO CERRADO` | Wladimir |
| 5 | `cdc-a-bronze`. Esperado: `cambios cargados: 30511` | Claude |
| 6 | Apagar la base y comprobar que no quedan reglas abiertas | Claude |
| 7 | Desplegar y correr silver. Esperado: 16 tablas cuadran; 11 clientes en Canadá | Claude |
| 8 | Desplegar y correr gold. Esperado: 5 804 625 tallos y venta de 1 879 547.66 | Claude |
| 9 | Correr las 12 consultas en Athena y comparar con este reporte | Claude |

### Costo estimado

| Concepto | Estimado |
| --- | --- |
| cdc-a-bronze, silver y gold, una corrida cada uno | $0.15 |
| Base encendida unos 40 minutos | $0.02 |
| S3 y Athena | menos de $0.01 |
| **Total** | **unos $0.20; tope $1** |

Es un cálculo con las duraciones de la parte B; gold nunca ha corrido en AWS y su duración es una suposición. Los jobs se apagan
solos. La base se apaga con `aws rds stop-db-instance --db-instance-identifier floricola-db` y AWS la vuelve a encender a los 7 días.

### Cómo volver atrás

| Si falla | Qué hacer |
| --- | --- |
| Durante el script | Nada: se deshace solo |
| Después de confirmar | El mismo comando con `--volver`. Genera otros 30 511 cambios; luego, pasos 5 a 8 |
| Silver o gold | Los datos de bronze no se tocan: se despliega el código del commit anterior y se corre otra vez |

Si `cdc-a-bronze` falla, la marca no avanza y los cambios se vuelven a leer.

## 4. Ensayo

PostgreSQL 18.7 y el script real de CloudShell en Amazon Linux 2023, con un `aws` simulado. La base partió de los precios que hay
hoy en AWS más los 4 cambios del CDC.

| Caso | Resultado |
| --- | --- |
| Clave mala | No cambia nada; puerto cerrado |
| Ctrl+C al pedir la clave | No cambia nada; puerto cerrado |
| Aplicar | CONFIRMADO, 31 segundos en total |
| Repetir | "estos precios ya estaban aplicados"; no cambia nada |
| Volver y aplicar otra vez | CONFIRMADO en los dos |

    pedido_lineas: se agrego el trigger del CDC
    pedido_lineas: 12689 filas con precio nuevo
    factura_lineas: 12689 filas con precio nuevo
    facturas: 5133 filas con precio nuevo
    Facturas anuladas por el CDC: 5130 anulada, 5131 anulada, 5133 anulada
    CONFIRMADO. 30511 cambios en el CDC: seq de 4 a 30515. Solo cambiaron los precios.
    PUERTO CERRADO: la regla de esta sesion ya no existe.

Al final, las 13 tablas son iguales a una base de referencia si se quitan las columnas de precio. La clave no apareció en pantalla.

**Hasta gold:** esos 30 511 cambios, sacados de PostgreSQL, se pasaron por silver y gold.

| | Antes | Después |
| --- | --- | --- |
| Tallos vendidos | 5 804 625 | 5 804 625 |
| Facturas emitidas / anuladas | 4976 / 157 | 4976 / 157 |
| Venta a precio de finca | 2 061 931.97 | 1 879 547.66 |
| Tablas de silver que cuadran | 16 de 16 | 16 de 16 |

## 5. Pruebas

Suite completa en Docker, partida para que termine antes:

| Parte | Resultado |
| --- | --- |
| Gold | 29 passed |
| Silver | 9 passed (4 + 5) |
| Resto (generador, precios, UPDATE con PostgreSQL real, ingesta, permisos, despliegue) | 43 passed |
| **Total** | **81 de 81** |

## 6. Lo que no está probado

- `cdc_a_bronze.py` con cambios reales: en el ensayo se copiaron a mano de la base a bronze. Es lo que probará el paso 5.
- Gold con Iceberg, su rol y las consultas nuevas en Athena.
- RDS usa 18.3 y el ensayo 18.7.
- El workflow de GitHub todavía no ha corrido.
