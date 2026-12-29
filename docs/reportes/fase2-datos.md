# Fase 2, parte A: datos corregidos

Fecha: 28 de diciembre de 2026. Datos sintéticos. Todo se corrió en local, en Docker; no se tocó AWS.

**Resultado:** la carga de Excel quedó corregida y las 24 pruebas pasan juntas en Docker.

## 1. Entorno oficial de pruebas

`Dockerfile`: Linux (Debian 12), Java 17.0.21, Python 3.12.16, PySpark 4.3.0, openpyxl 3.1.5, pytest 9.2.0.

    docker build -t floricola-pruebas .
    docker run --rm -v "${PWD}:/app:ro" floricola-pruebas

La imagen ocupa 1,49 GB. La suite completa tarda unos 11 minutos.

## 2. El error de la carga de Excel

El filtro conservaba una fila por archivo en lugar de la última carga completa. El control no lo vio,
porque `leidas` se contaba después del filtro. Salida del código anterior (leidas, validas, cuarentena, unificadas, cuadra):

    |excel_cosecha         |4     |3      |1         |0         |true  |
    |excel_mermas          |3     |3      |0         |0         |true  |
    |excel_precios         |1     |1      |0         |0         |true  |

**Corrección en `glue/silver.py`:**

- Se conservan todas las filas cuya carga es la más reciente de su archivo.
- `filas_esperadas` elige los archivos vigentes por su nombre, sin usar ese filtro, y cuenta sus filas.
  Si no coincide con lo leído, el job falla antes de escribir.
- Al empezar se liberan las tablas en caché de una corrida anterior.

## 3. La prueba falla con el código anterior y pasa con el corregido

Código anterior:

    tests/test_silver.py::test_excel_entran_todas_las_filas_de_los_archivos FAILED [ 25%]
    tests/test_silver.py::test_excel_cargado_dos_veces_no_se_duplica FAILED  [ 50%]
    tests/test_silver.py::test_excel_segunda_carga_distinta_reemplaza_a_la_primera FAILED [ 75%]
    tests/test_silver.py::test_excel_el_job_falla_si_no_entran_las_filas_esperadas FAILED [100%]
    E   AssertionError: assert {'mermas': 3,... 'precios': 1} == {'mermas': 67...'precios': 72}
    E     {'precios': 1} != {'precios': 72}
    E     {'mermas': 3} != {'mermas': 6796}
    E     {'cosecha': 4} != {'cosecha': 6807}
    E   AssertionError: assert {'mermas': 3,... 'precios': 1} == {'mermas': 67...'precios': 72}
    E     {'precios': 1} != {'precios': 72}
    E     {'mermas': 3} != {'mermas': 6796}
    E     {'cosecha': 4} != {'cosecha': 6807}
    E   AssertionError: assert {'mermas': 3,... 'precios': 1} == {'mermas': 67...'precios': 72}
    E     {'precios': 1} != {'precios': 72}
    E     {'mermas': 3} != {'mermas': 6796}
    E     {'cosecha': 4} != {'cosecha': 4592}
    E   Failed: DID NOT RAISE RuntimeError
    ================= 4 failed, 3 deselected in 523.34s (0:08:43) ==================
    salida 1

Código corregido:

    tests/test_silver.py::test_excel_entran_todas_las_filas_de_los_archivos PASSED [ 25%]
    tests/test_silver.py::test_excel_cargado_dos_veces_no_se_duplica PASSED  [ 50%]
    tests/test_silver.py::test_excel_segunda_carga_distinta_reemplaza_a_la_primera PASSED [ 75%]
    tests/test_silver.py::test_excel_el_job_falla_si_no_entran_las_filas_esperadas PASSED [100%]
    ================= 4 passed, 3 deselected in 479.78s (0:07:59) ==================
    salida 0

Las pruebas usan carpetas `fecha_carga=AAAA-MM-DD` y comparan con las filas contadas en los `.xlsx` generados:
6806 de cosecha (más 1 fila mala puesta a propósito), 6796 de mermas y 72 de precios.

## 4. Memoria

Liberar la caché no bastó: con la caché liberada, la segunda corrida seguida terminó en `OutOfMemoryError`.
Spark guardaba en memoria el texto del plan de cada consulta. `tests/conftest.py` crea una sola sesión que
limita ese texto y usa 2 GB. Es un ajuste de las pruebas; no cambia el job de AWS.

## 5. Todas las pruebas

    tests/test_erp_a_bronze.py::test_guarda_la_marca_antes_que_las_tablas PASSED [  4%]
    tests/test_generador.py::test_tablas_de_ventas_no_cambian PASSED         [  8%]
    tests/test_generador.py::test_exportable_acumulado_cubre_lo_vendido PASSED [ 12%]
    tests/test_generador.py::test_venta_sale_de_los_7_dias_previos PASSED    [ 16%]
    tests/test_generador.py::test_sobrante_entre_3_y_10_por_ciento PASSED    [ 20%]
    tests/test_generador.py::test_rechazo_cerca_de_5_por_ciento PASSED       [ 25%]
    tests/test_generador.py::test_rechazo_mas_alto_en_epoca_lluviosa PASSED  [ 29%]
    tests/test_generador.py::test_lotes_devoluciones_y_excel_salen_de_la_misma_cosecha PASSED [ 33%]
    tests/test_lambda.py::test_excel_correcto_se_convierte PASSED            [ 37%]
    tests/test_lambda.py::test_excel_con_otras_columnas_va_a_cuarentena PASSED [ 41%]
    tests/test_politica.py::test_lee_codigo_bronze_y_silver PASSED           [ 45%]
    tests/test_politica.py::test_solo_escribe_y_borra_en_silver PASSED       [ 50%]
    tests/test_politica_ingesta.py::test_lee_codigo_y_lee_escribe_bronze_y_control PASSED [ 54%]
    tests/test_politica_ingesta.py::test_escribe_solo_en_bronze_erp_cdc_y_control PASSED [ 58%]
    tests/test_politica_ingesta.py::test_borra_solo_en_bronze_erp_y_cdc PASSED [ 62%]
    tests/test_politica_ingesta.py::test_no_toca_silver_excel_ni_cuarentena PASSED [ 66%]
    tests/test_politica_ingesta.py::test_listar_solo_los_prefijos_permitidos PASSED [ 70%]
    tests/test_silver.py::test_por_defecto_no_se_pierde_ninguna_fila_repetida PASSED [ 75%]
    tests/test_silver.py::test_apartar_duplicados_pierde_cosecha_real PASSED [ 79%]
    tests/test_silver.py::test_cdc_solo_aplica_los_cambios_posteriores_a_la_foto PASSED [ 83%]
    tests/test_silver.py::test_excel_entran_todas_las_filas_de_los_archivos PASSED [ 87%]
    tests/test_silver.py::test_excel_cargado_dos_veces_no_se_duplica PASSED  [ 91%]
    tests/test_silver.py::test_excel_segunda_carga_distinta_reemplaza_a_la_primera PASSED [ 95%]
    tests/test_silver.py::test_excel_el_job_falla_si_no_entran_las_filas_esperadas PASSED [100%]
    ======================== 24 passed in 533.25s (0:08:53) ========================
    salida 0

**Antes hubo una corrida con 23 de 24.** Falló `test_apartar_duplicados_pierde_cosecha_real` (`6678 < 6678`),
y no por el Excel: desde el commit `8399d9b` el generador ya no produce entregas reales idénticas.
Las 128 filas repetidas del Excel de cosecha son dobles digitaciones. La prueba ahora arma su propio caso
de dos entregas idénticas. La regla no cambió: por defecto se marcan y no se borran.

## 6. Decisiones registradas

Umbral del 20 % para "clientes que están bajando", últimos 12 meses contra los 12 anteriores: `docs/metricas.md`.

## 7. Lo que no se probó

- Nada de esto corrió en AWS ni con Iceberg. Los jobs publicados siguen con el código anterior.
- La lectura de la marca y la lista de archivos se probaron en disco local, no en S3.
- Si la última carga de un Excel llega sin filas, el job se detiene con error; no hay prueba de ese caso.

## 8. Pendiente: parte B

Necesita el sí de Wladimir: crear el rol de ingesta, publicar los jobs, encender la base y recargar los datos.
