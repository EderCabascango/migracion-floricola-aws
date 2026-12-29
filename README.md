# Migración de datos de una florícola a AWS

Simulación con datos sintéticos. No es un sistema en producción.

## Arquitectura

    PostgreSQL (RDS) --carga completa / CDC (Glue)--> bronze (S3)
    Excel (S3) --Lambda--> CSV en bronze
    bronze --Glue--> silver (Iceberg) --> gold --> Athena / tablero

## Estructura

| Carpeta | Contenido |
| --- | --- |
| generador/ | Datos sintéticos con errores a propósito |
| sql/ | Esquema de origen y triggers de CDC |
| lambda/ | Excel a CSV, con validación de columnas |
| glue/ | Carga completa, CDC y silver |
| infra/ | Despliegue del código en AWS |
| tests/ | Pruebas del generador, la Lambda, la ingesta, silver y los permisos |
| Dockerfile | Entorno oficial de pruebas: Linux, Java 17 y PySpark |

## Pruebas

Se corren en Docker, desde la raíz del repositorio (PowerShell). No necesitan credenciales de AWS:

    docker build -t floricola-pruebas .
    docker run --rm -v "${PWD}:/app:ro" floricola-pruebas

## Fases

Una fase empieza cuando la anterior cumple su criterio de salida.

| Fase | Entrega | Criterio de salida | Estado |
| --- | --- | --- | --- |
| 0. Base del proyecto | Repositorio y pruebas | Pruebas en verde en local | Hecha |
| 1. Ingesta y silver | Bronze y silver en AWS | Las 16 tablas cuadran en AWS y se consultan en Athena | Hecha |
| 2. Gold y métricas | Hechos, dimensiones y diccionario de métricas | Cada pregunta del negocio se responde con una consulta | En curso: métricas aprobadas salvo la 7 (docs/metricas.md); datos corregidos en local (docs/reportes/fase2-datos.md) |
| 3. Conciliación y SQL | Origen contra destino y consultas avanzadas | Toda diferencia está explicada | Pendiente |
| 4. Operación | Horario, reintentos, alertas, MERGE incremental | Un fallo provocado avisa; repetir la corrida no duplica | Pendiente |
| 5. Reproducible | Infraestructura como código y pruebas automáticas | El entorno se crea y se borra desde el repositorio | Pendiente |
| 6. Plantilla y tablero | Configuración por finca y tablero | Una segunda finca sintética entra cambiando solo la configuración | Pendiente |
| 7. Cierre | Documentación final y borrado de recursos | Sin recursos encendidos en AWS | Pendiente |

## Lo que todavía no está probado

- `glue/erp_a_bronze.py` y `glue/cdc_a_bronze.py`: son versiones nuevas, sin fechas fijas. No se han ejecutado en AWS; los jobs que hoy existen allá tienen el código anterior.
- `glue/silver.py`: corrido en AWS con Iceberg una vez, con la versión anterior. La marca del CDC, la última carga de
  cada Excel y su control de filas solo están probados en Docker. Falta una segunda corrida sobre las tablas ya creadas.
- `infra/desplegar.sh`: probado solo con `silver`. El permiso del rol se aplica aparte (`infra/politica-silver.json`). No crea la base, el bucket, los roles ni la Lambda.

## Deudas conocidas

- Base de datos con dirección pública, limitada por IP.
- Clave guardada en la conexión de Glue; en producción va en un gestor de secretos.
- El CDC marca por número de secuencia: un cambio confirmado tarde podría saltarse.
- Silver reescribe las tablas en cada corrida; falta MERGE incremental.

## Regla sobre filas repetidas del Excel

El Excel no tiene identificador. Dos filas idénticas se conservan y se marcan en `posible_duplicado`.
Con `--duplicados apartar` se envían a cuarentena, pero eso elimina entregas reales que sean idénticas
(la prueba arma ese caso; los datos generados hoy no lo contienen).
