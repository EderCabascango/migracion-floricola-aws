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
| ✅ **Funciona en AWS** | Carga completa desde PostgreSQL, CDC con un cambio masivo de 30 511 filas, Excel a CSV con Lambda, silver y gold en Iceberg, y 13 consultas para el gerente en Athena. Las 16 tablas de silver cuadran y las consultas dan lo mismo que en local ([evidencia](docs/reportes/fase2-gold-aws.md)). La conciliación del origen al destino da 192 medidas y 0 diferencias sin explicar ([evidencia](docs/reportes/fase3-conciliacion-aws.md)) |
| 🧪 **Probado solo en local** | Que la conciliación detecte errores puestos a propósito, cuarentena con filas malas, y volver atrás el cambio de precios |
| ⏳ **Falta** | Consultas SQL avanzadas, horario y alertas, infraestructura como código y tablero (ver [Fases](#fases)) |

**Qué vale la pena mirar:** [silver](glue/silver.py) y [gold](glue/gold.py) (el job falla si algo no cuadra),
las [consultas](sql/consultas), el [diccionario de métricas](docs/metricas.md) y las [pruebas](tests).

## Estructura

| Carpeta | Contenido |
| --- | --- |
| generador/ | Datos sintéticos con errores a propósito |
| config/ | Reglas de negocio (países, San Valentín, umbrales de clientes, límite de cuarentena), diferencias esperadas de la conciliación y precios del generador, con sus [fuentes](docs/investigacion-precios.md) |
| sql/ | Esquema de origen, triggers de CDC, recarga de cosecha, cambio de precios, transformaciones de gold (`gold/`) y consultas del gerente (`consultas/`) |
| lambda/ | Excel a CSV, con validación de columnas, y la función que arranca el proceso y avisa por correo |
| glue/ | Carga completa, CDC, silver, gold y conciliación |
| infra/ | Despliegue del código en AWS, permisos y orquestación (Step Functions) |
| tests/ | Pruebas del generador, la Lambda, la ingesta, silver, gold, la recarga, el cambio de precios, el despliegue y los permisos |
| Dockerfile | Entorno oficial de pruebas: Linux, Java 17, PostgreSQL y el mismo Spark e Iceberg que Glue 6.0 |
| .github/workflows/ | Corre la suite en cada push, sin claves de AWS |

## Pruebas

La suite completa corre en GitHub en cada push, dividida en grupos (pestaña Actions). En la PC, solo pruebas sueltas: un contenedor
a la vez y con límite de memoria, desde la raíz del repositorio (PowerShell). No necesitan credenciales de AWS:

    docker build -t floricola-pruebas .
    docker run --rm --memory=3g -v "${PWD}:/app:ro" floricola-pruebas -q tests/test_desplegar.py

## Fases

Una fase empieza cuando la anterior cumple su criterio de salida.

| Fase | Entrega | Criterio de salida | Estado |
| --- | --- | --- | --- |
| 0. Base del proyecto | Repositorio y pruebas | Pruebas en verde en local | Hecha |
| 1. Ingesta y silver | Bronze y silver en AWS | Las 16 tablas cuadran en AWS y se consultan en Athena | Hecha |
| 2. Gold y métricas | Hechos, dimensiones y diccionario de métricas | Cada pregunta del negocio se responde con una consulta | Hecha ([reporte](docs/reportes/fase2-gold-aws.md)). La segunda corrida del CDC cargó 0 |
| 3. Conciliación y SQL | Origen contra destino y consultas avanzadas | Toda diferencia está explicada | En curso: conciliación hecha en AWS, 0 sin explicar ([diseño](docs/reportes/fase3-conciliacion.md), [resultado](docs/reportes/fase3-conciliacion-aws.md)). Faltan las consultas avanzadas |
| 4. Operación | Horario, reintentos, alertas, MERGE incremental | Un fallo provocado avisa; repetir la corrida no duplica | En curso: orquestación y alertas escritas y probadas sin AWS ([plan](docs/reportes/fase4-plan.md)). Faltan crearlas en AWS y MERGE |
| 5. Reproducible | Infraestructura como código y pruebas automáticas | El entorno se crea y se borra desde el repositorio | Pendiente |
| 6. Plantilla y tablero | Configuración por finca y tablero | Una segunda finca sintética entra cambiando solo la configuración | Pendiente |
| 7. Cierre | Documentación final y borrado de recursos | Sin recursos encendidos en AWS | Pendiente |

## Lo que todavía no está probado

- `glue/silver.py`: la cuarentena con filas malas y `--duplicados apartar` solo están probados en Docker.
- `glue/origen_a_auditoria.py` y `glue/conciliacion.py`: en AWS corrieron una vez y sin errores. Que detecten un error a propósito solo está probado en Docker.
- Las pruebas usan Spark 4.1.1 e Iceberg 1.11.0, como Glue 6.0, pero con un catálogo local y no el de Glue.
- El límite de 10 % en cuarentena y el nuevo orden de escritura de `glue/silver.py`: probados solo en Docker. En AWS sigue la versión anterior.
- Orquestación y alertas (`infra/proceso.asl.json`, `lambda/operacion`): probadas con un AWS de mentira; no están creadas en AWS.
- `infra/desplegar.sh`: probado en AWS con `silver`, `gold`, `bronze`, `cdc` y `conciliacion`; falta `lambda`. Los permisos de los roles se aplican
  aparte (`infra/politica-*.json`). No crea la base, el bucket, los roles de los jobs ni `excel-a-csv`.

## Deudas conocidas

- Base de datos con dirección pública, limitada por IP.
- Clave guardada en la conexión de Glue; en producción va en un gestor de secretos.
- El CDC marca por número de secuencia: un cambio confirmado tarde se salta. La conciliación lo detecta; no lo corrige.
- Silver reescribe las tablas en cada corrida; falta MERGE incremental.

## Regla sobre filas repetidas del Excel

El Excel no tiene identificador. Dos filas idénticas se conservan y se marcan en `posible_duplicado`.
Con `--duplicados apartar` se envían a cuarentena, pero eso elimina entregas reales que sean idénticas
(la prueba arma ese caso; los datos generados hoy no lo contienen).
