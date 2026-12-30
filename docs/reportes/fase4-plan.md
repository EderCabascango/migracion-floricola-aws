# Fase 4, entrega A: orquestación, reintentos y alertas (plan)

30 de diciembre de 2026. Región us-east-2. Datos sintéticos. **Nada de esto está creado en AWS.** Es código, pruebas y un plan para auditar.
MERGE incremental es la entrega B y no se empezó.

## 1. Cómo funciona

```mermaid
flowchart TD
    X["Excel nuevo"] --> L["excel-a-csv<br/>(ya existe)"]
    L -->|"CSV en bronze/excel_csv/"| F
    L -->|"rechazado, en cuarentena/excel/"| F
    H["Horario diario 02:00<br/>DESHABILITADO"] --> F
    M["bash infra/correr.sh base"] --> F
    B["Barrido, cada hora"] --> F
    F{{"floricola-operacion<br/>única puerta: ¿hay otra corrida?<br/>¿qué falta procesar?"}} -->|arranca una| P["Step Functions<br/>floricola-proceso"]
    P -->|al terminar| F
    F -->|solo si algo va mal| C["Correo (SNS)"]
```

El proceso, según quién lo pidió:

```mermaid
flowchart LR
    subgraph base["Pedido de la base"]
    A["Encender RDS<br/>y esperar"] --> D[cdc-a-bronze] --> O[origen-a-auditoria] --> Z["Apagar RDS<br/>y confirmar stopped"]
    end
    E["Excel: espera<br/>2 minutos"] --> S
    Z --> S[silver] --> R["¿cuarentena?<br/>¿países?"] --> G[gold] -->|solo base| K[conciliacion] --> Q["borrar<br/>auditoria/origen/"]
    D & O -.->|si falla| Z
    Z -.->|si hubo fallo| N["Termina en fallo:<br/>correo"]
    S & G & K -.->|si falla| N
```

Archivos: definición en [infra/proceso.asl.json](../../infra/proceso.asl.json), función en
[lambda/operacion](../../lambda/operacion/lambda_function.py), despliegue en [infra/orquestacion.sh](../../infra/orquestacion.sh).

## 2. Las reglas, y cómo se cumplen

### Nunca dos corridas a la vez, y ningún Excel perdido

- **Una sola puerta.** Todo arranque pasa por la función `floricola-operacion`.
- **Un turno.** Antes de arrancar, la función escribe su nombre en `control/orquestacion/turno.txt` con una escritura condicional de S3: si dos
  llamadas compiten, S3 acepta solo una. Si el dueño del turno ya terminó, el turno está libre; no hay candado que se quede trabado.
- **Mira el estado, no los avisos.** Hay Excel pendiente si algún CSV es más nuevo que el último arranque de silver. Silver siempre lee todos los CSV.
  - *Varios juntos:* el primero arranca la corrida, que espera 2 minutos. Los demás ven que hay una en curso y no hacen nada. Silver los lee todos.
  - *Uno a mitad:* cuando la corrida termina, la función vuelve a mirar, ve un CSV más nuevo que silver y arranca otra.
- **Pedido manual o del horario durante otra corrida:** queda anotado y arranca al terminar.
- **Arranque por fuera**, por ejemplo desde la consola: el primer paso comprueba el turno y la corrida se detiene sin tocar nada.

Lo que escribe el proceso no lo vuelve a disparar: los avisos solo miran `bronze/excel_csv/*.csv` y `cuarentena/excel/`, y ningún job escribe ahí.

### Reintentos: uno por paso, solo si el fallo es temporal

Glue devuelve siempre el mismo código de error, así que se distingue por el mensaje:

| Tipo | Ejemplos | Qué hace |
| --- | --- | --- |
| De datos o de configuración | "No cuadra", "Gold no se escribio", "diferencias sin explicar", columnas distintas, falta un permiso | Avisa. No reintenta |
| Temporal | Sin conexión con la base, Glue no liberó el job, AWS saturado, Glue perdió una máquina | Espera 1 minuto y repite el paso, una vez |
| Tiempo agotado o no reconocido | Cualquier otro | Avisa. No reintenta: primero hay que entenderlo |

- Si un mensaje tiene señales de los dos tipos, manda el de datos.
- **Un caso especial:** "entraron N filas y los archivos vigentes tienen M" se trata como temporal. Silver lee los Excel dos veces, y un archivo que
  llega entre las dos lecturas produce ese error. Si se repite, avisa.
- Una prueba comprueba que esos textos siguen existiendo en `glue/`.

### La base se apaga siempre

- Si falla un paso con la base encendida, el proceso va directo a apagarla y solo después termina en fallo.
- Si AWS rechaza el pedido de apagar, insiste cada 30 segundos, hasta 30 minutos. **Es la única excepción a "un reintento"**, porque dejarla encendida cuesta.
- Silver no arranca hasta ver la base en `stopped`.
- Si no lo logra, el correo dice "PUEDE SEGUIR ENCENDIDA Y COBRANDO".
- Si alguien detiene la corrida a mano, el proceso ya no puede apagarla: la apaga el barrido, en una hora como máximo.

### Correos

Llegan por: fallo de un paso, corrida detenida o sin tiempo, Excel rechazado, filas en cuarentena, clientes con país por revisar y base encendida
sin corrida. Si todo sale bien, no llega nada. Ejemplo real de las pruebas:

    Asunto: Floricola: fallo en cdc-a-bronze

    Paso que falló: cdc-a-bronze
    Motivo: Fallo no reconocido. Hay que leer el log antes de repetir.
    Hora: 04/01/2027 10:04 (hora de Ecuador)
    Corrida: base-20270104-150000
    Log: https://us-east-2.console.aws.amazon.com/gluestudio/home?region=us-east-2#/job/cdc-a-bronze/run/jr_1
    o CloudWatch, grupo /aws-glue/jobs/error, registro jr_1

    Los pasos siguientes no corrieron.

- **Sin datos de clientes:** el mensaje original del error nunca viaja, solo una frase fija. Tampoco el nombre del Excel rechazado.
- El asunto va sin tildes porque SNS no las admite.
- Mientras haya filas en cuarentena, cada corrida vuelve a avisar.
- Si falla la propia función que avisa, o `excel-a-csv`, avisa una alarma de CloudWatch. Ese correo llega en inglés.

## 3. Recursos nuevos

| Recurso | Nombre | Para qué |
| --- | --- | --- |
| Step Functions Standard | `floricola-proceso` | El orden, los reintentos y el apagado |
| Lambda | `floricola-operacion` | Puerta única, clasificación de fallos, correos y borrado de la copia |
| Tema de SNS | `floricola-alertas` | Correo. Hay que aceptar la suscripción |
| EventBridge Scheduler | `floricola-diario` | 02:00, America/Guayaquil. **Deshabilitado** |
| EventBridge Scheduler | `floricola-barrido` | Cada hora, al minuto 30. **Habilitado** (decisión 2) |
| Regla de EventBridge | `floricola-fin-de-corrida` | Avisa a la función que una corrida terminó |
| Alarmas de CloudWatch | 2 | Fallos de `floricola-operacion` y de `excel-a-csv` |
| Avisos del bucket | 2, sumados al que ya existe | CSV nuevo y Excel rechazado |
| Roles | 3 | Proceso, función y horario |
| Grupo de registros | `/aws/lambda/floricola-operacion` | Se borra solo a los 30 días |

**Permisos** ([proceso](../../infra/politica-proceso.json), [función](../../infra/politica-operacion.json), [horario](../../infra/politica-horario.json)):

- El proceso corre solo esos 5 jobs, enciende y apaga solo `floricola-db` y llama solo a esa función.
- La función publica solo en ese tema y arranca solo ese proceso. Borra solo `auditoria/origen/` y sus propios pedidos.
- De los datos, la función lee solo dos tablas de silver, `cuarentena` y `avisos`, y las cuenta.
- El horario solo llama a la función.

**Avisos del bucket.** AWS reemplaza toda la configuración al escribirla. [infra/avisos_s3.py](../../infra/avisos_s3.py) lee la actual, guarda un respaldo,
agrega lo nuevo, escribe y vuelve a leer. Si algo no coincide, restaura lo anterior. Hoy hay un solo aviso, el de `excel-a-csv`, y se conserva igual.

## 4. Costo

**Glue 6.0 cuesta $0.308 por DPU-hora en us-east-2.** Comprobado el 30 de diciembre de 2026 en la lista de precios de AWS (`aws pricing`):
"$0.308 per Data Processing Unit-Hour for AWS Glue ETL Job Run Glue 6.0+". Los $0.44 son de versiones anteriores. Los reportes ya escritos no se
corrigen: sus costos de Glue estaban un 43 % por encima.

Con las duraciones reales medidas en AWS:

| Concepto | Corrida de la base | Corrida de Excel |
| --- | --- | --- |
| cdc-a-bronze (113 DPU-s) | $0.010 | |
| origen-a-auditoria (154) | $0.013 | |
| silver (617) | $0.053 | $0.053 |
| gold (231) | $0.020 | $0.020 |
| conciliacion (316) | $0.027 | |
| Base e IP pública, unos 12 minutos | $0.004 | |
| **Total** | **$0.13** | **$0.07** |

| Al mes | Costo |
| --- | --- |
| Horario diario deshabilitado, sin corridas | $0 |
| Horario diario habilitado, 30 corridas | $3.80 |
| Cada corrida de Excel | $0.07 |
| Step Functions: unas 70 transiciones por corrida de la base y 9 por la de Excel | $0 hasta 4000 al mes; después, $0.025 cada 1000 |
| Lambda, SNS, Scheduler y 2 alarmas | $0 dentro de los límites gratuitos |

El disco de la base (20 GB) se paga aparte, igual que hoy. No se revisó la factura ni cuánto crédito queda.
**En el peor caso**, un paso que llega a los 15 minutos cuesta $0.15, y no se reintenta.

## 5. Crear, usar, apagar y borrar

```powershell
bash infra/desplegar.sh orquestacion <correo>
```

Crea todo sin ejecutar nada. Se puede repetir: actualiza y respeta el estado de los horarios. El correo no queda en el repositorio.

| Para | Comando |
| --- | --- |
| Correr con la base | `bash infra/correr.sh base` |
| Repetir silver y gold | `bash infra/correr.sh excel` |
| Habilitar el horario diario | `bash infra/desplegar.sh horario diario ENABLED` |
| Deshabilitarlo | `bash infra/desplegar.sh horario diario DISABLED` |
| Trabajar a mano con la base sin que se apague | `bash infra/desplegar.sh horario barrido DISABLED`, y al terminar `ENABLED` |
| **Borrar todo lo de la fase 4** | `bash infra/desplegar.sh orquestacion-borrar` |

Se corren en Git Bash, con `AWS_PROFILE=floricola`. Borrar no toca los jobs, los datos, la base ni `excel-a-csv`, y se niega si hay una corrida en curso.

## 6. Decisiones que propongo

| # | Decisión | Propuesta | Alternativa |
| --- | --- | --- | --- |
| 1 | Si la base ya estaba encendida al empezar | Usarla y **apagarla igual** al terminar. Encendida sin motivo es el caso más probable, y así la regla no tiene excepciones | Dejarla como estaba y avisar. Protege a quien trabaja a mano, pero puede quedar cobrando |
| 2 | La base que se enciende sola a los 7 días | **Un barrido cada hora:** si está encendida y no hay corrida, la apaga y avisa. Con una corrida en curso no hace nada. Cuesta como máximo 1 hora de base ($0.02). También recupera un Excel cuyo aviso se haya perdido | Reaccionar al evento de RDS. Es inmediato, pero si el evento se pierde la base queda encendida, y no pude comprobar su formato exacto |
| 3 | Hora del horario diario | 02:00, cuando nadie usa la base | Otra hora: es un dato en `infra/orquestacion.sh` |
| 4 | Espera para juntar Excel | 2 minutos | Más tiempo junta más archivos y demora el resultado |
| 5 | Turno | Un archivo en S3 con escritura condicional | Tabla de DynamoDB: otro recurso para lo mismo. Reservar la función a una sola ejecución no se puede: la cuenta admite 10 en total |
| 6 | Copia `auditoria/origen/` si la conciliación falla | Se conserva para investigar. La siguiente corrida la reemplaza | Borrarla siempre: no quedan datos de más, pero hay que encender la base para investigar |
| 7 | Cuarentena o países por revisar | Avisar y seguir con gold, como hoy | Detener el proceso |

**La decisión 2 tiene una consecuencia:** si enciendes la base a mano, el barrido la apaga en menos de una hora, salvo que lo deshabilites antes.

## 7. Pruebas hechas

- **Un AWS de mentira** ([tests/mundo.py](../../tests/mundo.py)) ejecuta la definición real con el código real de la función: orden, reintentos, apagado
  en cada fallo, Excel juntos y a mitad, pedidos en espera, dos llamadas que compiten, barrido y correos.
- **Políticas:** acciones y recursos exactos. Los 5 jobs de la definición son los 5 del permiso.
- **Despliegue:** crear, repetir y borrar con un `aws` de mentira. El aviso del bucket que ya existía queda igual después de crear y de borrar.
- **Contra AWS, sin crear nada:** `validate-state-machine-definition` acepta la definición, `test-state` da lo esperado en 5 estados y Access Analyzer no
  tiene observaciones sobre las 3 políticas. La consulta de cuarentena y países corrió en Athena: hoy da 0 y 0.

## 8. Plan de la prueba en AWS (falta aprobar)

Tope propuesto: $1. Máximo 3 corridas por job. La base se enciende dos veces, en los pasos 4 y 6.

| # | Paso | Qué se espera | Costo |
| --- | --- | --- | --- |
| 1 | Crear con `orquestacion <correo>` y aceptar la suscripción | Diario deshabilitado. El aviso de `excel-a-csv` sigue. Nada corre | $0 |
| 2 | **Corrida por Excel:** subir juntos `precios.xlsx` y un Excel de cosecha, los mismos de hoy, con la fecha de carga del día | Una sola corrida: silver y gold. Mismas cifras que hoy, porque silver usa solo la última carga de cada archivo. Sin correo y sin encender la base | $0.07 |
| 3 | **Excel rechazado:** subir un `.xlsx` de prueba con otras columnas | Correo. No arranca ninguna corrida. El archivo queda en `cuarentena/excel/` | $0 |
| 4 | **Fallo a propósito:** guardar `control/cdc_ultimo.txt` (hoy 30515), poner el texto `prueba` y correr `base` | `cdc-a-bronze` falla antes de leer o escribir datos, no se reintenta, no corre nada más, la base queda en `stopped` y llega el correo | $0.02 |
| 5 | Restaurar la marca a 30515 y leerla de vuelta | 30515 | $0 |
| 6 | **Corrida por la base:** `bash infra/correr.sh base` | CDC en 0, base apagada, silver, gold, conciliación con 0 sin explicar, `auditoria/origen/` vacía. Sin correo | $0.13 |
| 7 | Comparar en Athena las cifras de control y el resumen de la conciliación con los de la fase 3 | Iguales | $0 |
| | **Total** | | **Unos $0.22** |

**Por qué ese fallo no daña datos.** El job lee la marca antes que la base y con un texto no puede seguir. Si alguien olvidara restaurarla, el CDC fallaría
en cada corrida con su correo; no cargaría nada dos veces. El paso 6 no empieza sin comprobar el 5.

**Si algo sale mal:** `orquestacion-borrar` deja AWS como hoy, y la base se apaga a mano:

    aws rds stop-db-instance --db-instance-identifier floricola-db --region us-east-2 --profile floricola

## 9. Lo que falta o no se probó

- **Nada corrió en AWS:** ni los permisos en uso, ni los correos, ni los avisos del bucket, ni los horarios. Puede faltar un permiso que solo se vea al ejecutar.
- **6 de enero de 2027, 12:44:** la base se enciende sola. Si la fase 4 todavía no está creada, hay que apagarla a mano. Si se corre la prueba antes, la fecha pasa a 7 días después.
- **Reintento del CDC:** si el job muriera después de escribir y antes de guardar la marca, repetirlo cargaría esos cambios dos veces. Silver no se altera, porque usa
  el último cambio de cada fila, pero la conciliación lo marcaría. No se corrige aquí.
- **Un Excel que falla a mitad de la conversión** no va a cuarentena. Llega la alarma de CloudWatch, no el correo en español.
- **Avisos repetidos:** EventBridge puede entregar un evento dos veces. Podría llegar un correo doble; no una corrida doble.
- `desplegar.sh lambda`, la opción anterior para `excel-a-csv`, usa `zip`, que no está en la PC. Lo nuevo no lo necesita.
