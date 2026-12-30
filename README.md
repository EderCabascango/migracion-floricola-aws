# Migración de datos de una florícola a AWS

> **Es una simulación.** Todos los datos son sintéticos: no hay clientes ni ventas de ninguna empresa real. Los precios se
> simulan a partir de [fuentes públicas](docs/investigacion-precios.md). No es un sistema en producción.

**El problema.** Una florícola tiene sus datos repartidos entre la base de su sistema (cosecha, pedidos, facturas) y archivos
de Excel. Los nombres vienen escritos de varias formas, hay filas repetidas y las facturas cambian después de emitidas.
Responder "¿qué variedad vende más?" o "¿qué clientes están comprando menos?" exige juntar todo a mano.

**La solución.** Un proceso que lleva esos datos a AWS, los limpia, comprueba que no se pierda ni una fila y deja tablas listas
para responder las preguntas del gerente con una consulta.

```mermaid
flowchart LR
    PG[("PostgreSQL<br/>RDS")] -->|"carga completa y CDC<br/>Glue"| B["bronze<br/>S3, datos tal como llegan"]
    XL["Excel<br/>S3"] -->|Lambda| B
    B -->|"Glue: limpia,<br/>unifica y valida"| S["silver<br/>Iceberg"]
    S -->|"cuarentena y<br/>tabla de calidad"| S
    S -->|"Glue: reglas<br/>de negocio"| G["gold<br/>Iceberg"]
    G --> A["Athena<br/>preguntas del gerente"]
```

| | Estado |
| --- | --- |
| ✅ **Funciona en AWS** | Carga completa y lectura de cambios desde PostgreSQL, Excel a CSV con Lambda, silver en Iceberg y consultas en Athena. En las 16 tablas, filas leídas = válidas + cuarentena + unificadas ([evidencia](docs/reportes/fase2-datos-aws.md)) |
| 🧪 **Probado solo en local** | Gold con sus controles y 12 consultas para el gerente ([resultados](docs/reportes/fase2-precios.md)); cambio masivo de precios a través del CDC |
| ⏳ **Falta** | Desplegar gold, conciliación, horario y alertas, infraestructura como código y tablero (ver [Fases](#fases)) |

**Qué vale la pena mirar:** [silver](glue/silver.py) y [gold](glue/gold.py) (el job falla si algo no cuadra),
las [consultas](sql/consultas), el [diccionario de métricas](docs/metricas.md) y las [pruebas](tests).

## Estructura

| Carpeta | Contenido |
| --- | --- |
| generador/ | Datos sintéticos con errores a propósito |
| config/ | Reglas de negocio (países, San Valentín, umbrales de clientes) y precios del generador, con sus [fuentes](docs/investigacion-precios.md) |
| sql/ | Esquema de origen, triggers de CDC, recarga de cosecha, cambio de precios, transformaciones de gold (`gold/`) y consultas del gerente (`consultas/`) |
| lambda/ | Excel a CSV, con validación de columnas |
| glue/ | Carga completa, CDC, silver y gold |
| infra/ | Despliegue del código en AWS |
| tests/ | Pruebas del generador, la Lambda, la ingesta, silver, gold, la recarga, el cambio de precios, el despliegue y los permisos |
| Dockerfile | Entorno oficial de pruebas: Linux, Java 17, PySpark y PostgreSQL |
| .github/workflows/ | Corre la suite en cada push, sin claves de AWS |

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
| 2. Gold y métricas | Hechos, dimensiones y diccionario de métricas | Cada pregunta del negocio se responde con una consulta | En curso: métricas aprobadas (docs/metricas.md); gold hecho y probado en local (docs/reportes/fase2-precios.md); falta desplegarlo en AWS |
| 3. Conciliación y SQL | Origen contra destino y consultas avanzadas | Toda diferencia está explicada | Pendiente |
| 4. Operación | Horario, reintentos, alertas, MERGE incremental | Un fallo provocado avisa; repetir la corrida no duplica | Pendiente |
| 5. Reproducible | Infraestructura como código y pruebas automáticas | El entorno se crea y se borra desde el repositorio | Pendiente |
| 6. Plantilla y tablero | Configuración por finca y tablero | Una segunda finca sintética entra cambiando solo la configuración | Pendiente |
| 7. Cierre | Documentación final y borrado de recursos | Sin recursos encendidos en AWS | Pendiente |

## Lo que todavía no está probado

- `glue/cdc_a_bronze.py`: en AWS corrió con 0 cambios nuevos. Falta una corrida con cambios reales y el código actual;
  la primera será el cambio de precios (30 511 cambios), ya ensayado en local.
- `glue/silver.py`: la cuarentena con filas malas y `--duplicados apartar` solo están probados en Docker.
- `glue/gold.py` y la regla de países de silver: solo en Docker, con Parquet. Faltan Iceberg, el rol y Athena.
- `infra/desplegar.sh`: probado en AWS con `silver`, `bronze` y `cdc`; `gold` solo con un `aws` simulado; falta `lambda`. Los permisos de los roles se aplican
  aparte (`infra/politica-*.json`). No crea la base, el bucket, los roles ni la Lambda.

## Deudas conocidas

- Base de datos con dirección pública, limitada por IP.
- Clave guardada en la conexión de Glue; en producción va en un gestor de secretos.
- El CDC marca por número de secuencia: un cambio confirmado tarde podría saltarse.
- Silver reescribe las tablas en cada corrida; falta MERGE incremental.

## Regla sobre filas repetidas del Excel

El Excel no tiene identificador. Dos filas idénticas se conservan y se marcan en `posible_duplicado`.
Con `--duplicados apartar` se envían a cuarentena, pero eso elimina entregas reales que sean idénticas
(la prueba arma ese caso; los datos generados hoy no lo contienen).
