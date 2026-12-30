#!/bin/bash
# Publica en AWS el codigo del repositorio. Uso: bash infra/desplegar.sh silver|gold|bronze|cdc|conciliacion|lambda
#   Fase 4: orquestacion <correo> | orquestacion-borrar | horario diario|barrido ENABLED|DISABLED
# Desplegar no ejecuta nada; los jobs de Glue cuestan mientras corren.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_DEFAULT_REGION=us-east-2
BUCKET=${BUCKET:-fuyu-floricola-lake-wladi}
ROL=AWSGlueServiceRole-floricola
ROL_INGESTA=floricola-ingesta-glue   # solo bronze/erp, bronze/cdc y control; sin acceso a silver ni excel
ROL_GOLD=floricola-gold-glue         # lee silver y configuracion, solo escribe en gold (infra/politica-gold.json)
ROL_CONCILIACION=floricola-conciliacion-glue   # lee la base y las tres capas, solo escribe en auditoria (infra/politica-conciliacion.json)

job() {   # nombre, archivo, argumentos JSON, conexion (opcional), rol (opcional)
  aws s3 cp "glue/$2" "s3://$BUCKET/scripts/$2"
  local def="{\"Role\":\"${5:-$ROL}\",\"Command\":{\"Name\":\"glueetl\",\"ScriptLocation\":\"s3://$BUCKET/scripts/$2\",\"PythonVersion\":\"3\"},\"GlueVersion\":\"6.0\",\"WorkerType\":\"G.1X\",\"NumberOfWorkers\":2,\"Timeout\":15,\"MaxRetries\":0,\"DefaultArguments\":$3${4:+,\"Connections\":{\"Connections\":[\"$4\"]\}}}"
  if aws glue get-job --job-name "$1" >/dev/null 2>&1; then
    aws glue update-job --job-name "$1" --job-update "$def" >/dev/null
  else
    aws glue create-job --name "$1" --cli-input-json "$def" >/dev/null
  fi
  echo "job $1 publicado. Para ejecutarlo: aws glue start-job-run --job-name $1"
}

configuracion() {   # reglas de negocio que leen silver y gold
  aws s3 cp config/negocio.json "s3://$BUCKET/config/negocio.json"
}

case "${1:-}" in
  silver) configuracion
          job bronze-a-silver silver.py "{\"--datalake-formats\":\"iceberg\",\"--base\":\"s3://$BUCKET\"}" ;;
  gold)   configuracion
          aws s3 cp sql/gold "s3://$BUCKET/scripts/gold" --recursive --exclude "*" --include "*.sql"
          job silver-a-gold gold.py "{\"--datalake-formats\":\"iceberg\",\"--base\":\"s3://$BUCKET\"}" "" "$ROL_GOLD" ;;
  bronze) job erp-a-bronze erp_a_bronze.py "{\"--BASE\":\"s3://$BUCKET\",\"--CONEXION\":\"rds-floricola\"}" rds-floricola "$ROL_INGESTA" ;;
  cdc)    job cdc-a-bronze cdc_a_bronze.py "{\"--BASE\":\"s3://$BUCKET\",\"--CONEXION\":\"rds-floricola\"}" rds-floricola "$ROL_INGESTA" ;;
  conciliacion)   # dos jobs: el primero necesita la base encendida; el segundo no se conecta a ella
          aws s3 cp config/conciliacion.json "s3://$BUCKET/config/conciliacion.json"
          job origen-a-auditoria origen_a_auditoria.py "{\"--BASE\":\"s3://$BUCKET\",\"--CONEXION\":\"rds-floricola\"}" rds-floricola "$ROL_CONCILIACION"
          job conciliacion conciliacion.py "{\"--datalake-formats\":\"iceberg\",\"--base\":\"s3://$BUCKET\"}" "" "$ROL_CONCILIACION" ;;
  lambda)
    t=$(mktemp -d); cp lambda/excel_a_csv/lambda_function.py "$t/"
    pip3 install -q openpyxl -t "$t"; (cd "$t" && zip -qr funcion.zip .)
    aws lambda update-function-code --function-name excel-a-csv --zip-file "fileb://$t/funcion.zip" >/dev/null
    echo "lambda excel-a-csv actualizada" ;;
  orquestacion)        exec bash infra/orquestacion.sh crear "${2:-}" ;;
  orquestacion-borrar) exec bash infra/orquestacion.sh borrar ;;
  horario)             exec bash infra/orquestacion.sh horario "${2:-}" "${3:-}" ;;
  *) echo "Uso: bash infra/desplegar.sh silver|gold|bronze|cdc|conciliacion|lambda|orquestacion <correo>|orquestacion-borrar|horario <cual> <estado>"; exit 1 ;;
esac
