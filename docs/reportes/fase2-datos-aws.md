# Fase 2, parte B: datos recargados en AWS

Fecha: 29 de diciembre de 2026. Región us-east-2. Datos sintéticos. Horas locales.

**Resultado:** las cuatro tablas de cosecha se recargaron en la base, los tres jobs corrieron a la primera y las
16 tablas de silver cuadran. Todos los valores esperados coinciden. Queda una decisión: `Canada` y `Canadá` (sección 5).

## 1. Qué se hizo

| Paso | Resultado |
| --- | --- |
| Rol `floricola-ingesta-glue` | Creado. Solo lo asume Glue; tiene `AWSGlueServiceRole` y la política en línea `ingesta-lake` |
| Jobs | `erp-a-bronze`, `cdc-a-bronze` y `bronze-a-silver` publicados; el código en S3 es igual al del repositorio |
| Datos generados | 6678 líneas de cosecha; Excel: 6806 de cosecha, 6796 de mermas y 72 de precios |
| Recarga | Ejecutada por Wladimir en CloudShell: CONFIRMADO |
| Bronze | 13 tablas con `fecha_carga=2026-12-29`; marca del CDC: 4 |
| CDC | 0 cambios cargados; `control/cdc_ultimo.txt` sigue en 4 |
| Excel | 7 archivos subidos; la Lambda creó sola los 7 CSV, con las mismas filas. La carga del 24 de diciembre se conserva |

## 2. La recarga y el problema de conexión

El primer intento, desde la PC, no logró llegar al puerto 5432. La IP pública de la PC cambiaba entre tres
direcciones y ninguna, autorizada de una en una, dejó entrar. Causa probable, no demostrada: el proveedor de internet usa
otra IP de salida hacia la base. Se cerró el puerto, se apagó la base y se pasó a CloudShell.

`sql/recargar_cloudshell.sh` abre el puerto solo para la IP de la sesión, comprueba la conexión, pide la clave oculta y
cierra la regla al salir. `sql/recargar_cosecha.py` hace la recarga en una transacción que confirma solo si todo cuadra.
Resultado informado por Wladimir (la salida completa no se guardó):

    recepciones 1866, recepcion_lineas 6678, lotes 6678, recepcion_devoluciones 6667; cambios sigue en 4
    CONFIRMADO / PUERTO CERRADO

Después, `erp-a-bronze` leyó de la base esos mismos conteos.

## 3. Corridas y costo

| Job | Corridas | Estado | Duración | DPU-segundos | Costo estimado |
| --- | --- | --- | --- | --- | --- |
| erp-a-bronze | 1 de 3 | SUCCEEDED | 83 s | 166 | $0.020 |
| cdc-a-bronze | 1 de 3 | SUCCEEDED | 65 s | 130 | $0.016 |
| bronze-a-silver | 1 de 3 | SUCCEEDED | 224 s | 448 | $0.055 |

Glue: $0.09, a $0.44 por DPU-hora. La base estuvo encendida dos ratos, algo más de media hora en total: cerca de $0.01.
Athena leyó 1.1 MB: fracciones de centavo. **Total estimado: unos $0.10**, con tope de $1. No se revisó la factura.

## 4. Verificación en Athena

```text
a) calidad
tabla                   leidas  validas  cuarentena  unificadas  cuadra
clientes                46      40       0           6           true
cultivos                4       4        0           0           true
excel_cosecha           6806    6806     0           0           true
excel_mermas            6796    6796     0           0           true
excel_precios           72      72       0           0           true
factura_lineas          12695   12695    0           0           true
facturas                5133    5133     0           0           true
lotes                   6678    6678     0           0           true
motivos_devolucion      5       5        0           0           true
pedido_lineas           12695   12695    0           0           true
pedidos                 5133    5133     0           0           true
productos               24      24       0           0           true
recepcion_devoluciones  6667    6667     0           0           true
recepcion_lineas        6678    6678     0           0           true
recepciones             1866    1866     0           0           true
variedades              10      6        0           4           true

b) cuarentena
filas
0

c) conteo directo
tabla                   en_athena  validas  igual
clientes                40         40       true
cultivos                4          4        true
excel_cosecha           6806       6806     true
excel_mermas            6796       6796     true
excel_precios           72         72       true
factura_lineas          12695      12695    true
facturas                5133       5133     true
lotes                   6678       6678     true
motivos_devolucion      5          5        true
pedido_lineas           12695      12695    true
pedidos                 5133       5133     true
productos               24         24       true
recepcion_devoluciones  6667       6667     true
recepcion_lineas        6678       6678     true
recepciones             1866       1866     true
variedades              6          6        true

d) facturas
estado   n
anulada  157
emitida  4976

e) Canada
pais    n
Canada  10
Canadá  1

f) cosechado y vendido
exportable  total    rechazado  vendido
6162419     6495164  332745     5804625

g) por variedad
nombre        exportable  vendido  sobrante  pct
Freedom       2120650     2001400  119250    6.0
Explorer      1246936     1174850  72086     6.1
Pink Floyd    870356      817700   52656     6.4
Mondial       739895      695750   44145     6.3
Vendela       683283      642825   40458     6.3
High & Magic  501299      472100   29199     6.2

h) facturas anuladas en la prueba del CDC
secuencial  estado   pedido      variedad    tallos
5130        anulada  despachado  Mondial     375
5130        anulada  despachado  Pink Floyd  1350
5131        anulada  despachado  Freedom     275
5131        anulada  despachado  Mondial     525
5131        anulada  despachado  Pink Floyd  800
5131        anulada  despachado  Vendela     550
5133        anulada  despachado  Mondial     700
5133        anulada  despachado  Vendela     950

i) duplicados del Excel
posible_duplicado  n
false              6550
true               256

j) historial Iceberg
operation  n
overwrite  2

k) variedades sin mapear
cosecha  venta
0        0

bytes leidos 1129568
```

- **Vendido:** 5 804 625, contra 5 810 150 del generador. La diferencia, 5 525 tallos, son exactamente las facturas
  5130 (1 725), 5131 (2 150) y 5133 (1 650), anuladas para probar el CDC. Sus pedidos siguen como despachados.
- **Cosechado contra vendido:** sobran 357 794 tallos, el 5,8 % de lo exportable. Ninguna variedad vende más de lo que cosecha.
- **Dos cargas de Excel:** silver tomó solo la más reciente; las filas no se duplicaron.
- **Iceberg:** la segunda corrida reemplazó tablas ya creadas sin error (punto que faltaba probar en la fase 1).

## 5. Para decidir: Canada y Canadá

Hay 1 cliente en `Canadá`, como se esperaba, pero otros 10 están en `Canada`, sin tilde. El primero lo escribió la prueba
del CDC (cambio 4, `Cliente Demo 36`, comprobado en `bronze/cdc`); los demás vienen del generador. La venta por país los mostraría como dos países. No se ajustó: es una regla de negocio.

## 6. Estado final

- **Base:** `floricola-db` apagada desde las 16:10. AWS la enciende sola el **5 de enero de 2027 hacia las 16:10**.
  Apagada no cobra cómputo, pero sí su disco de 20 GB (unos $2.30 al mes). Para apagarla otra vez:
  `aws rds stop-db-instance --db-instance-identifier floricola-db --profile floricola --region us-east-2`
- **Puerto 5432:** sin ninguna IP externa autorizada. Se quitaron la regla temporal y dos reglas viejas de CloudShell.
  Solo queda la regla interna del propio grupo, que usa Glue.
- **Rol `floricola-ingesta-glue`:** activo, sin costo. Los jobs de ingesta ya no usan `AWSGluePowerUserRole`, que sigue existiendo.
- **Jobs y Lambda:** no cobran mientras no corren.
- **Paquete de recarga:** queda en `scripts/recarga/` del bucket (1 MB, sin claves).

## 7. Pruebas

Suite oficial en Docker, en dos partes: 7 de silver y 22 del resto. **29 de 29 pasan.** Después de esa corrida no cambió el código.
La recarga se ensayó con PostgreSQL 16 y SSL: confirma con datos buenos; con clave mala, Ctrl+C o base sin
respuesta no cambia nada y cierra la regla.

## 8. Lo que no se probó

- `cdc-a-bronze` con cambios nuevos: esta vez había 0.
- La cuarentena en AWS con filas malas: quedó vacía. Tampoco `--duplicados apartar` en AWS.
- La conexión de la recarga va cifrada, pero no verifica el certificado del servidor (`sslmode=require`).
- La conexión de Glue a la base no exige SSL (`JDBC_ENFORCE_SSL=false`); ya estaba así.
- El costo real en la factura.
