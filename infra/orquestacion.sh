#!/bin/bash
# Fase 4: crea, borra o enciende la orquestacion y las alertas. Se usa a traves de infra/desplegar.sh.
#   crear <correo> | borrar | horario diario|barrido ENABLED|DISABLED
# El correo y el numero de cuenta no estan en el repositorio: el correo se pasa aqui y la cuenta se le pregunta a AWS.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_DEFAULT_REGION=us-east-2 MSYS_NO_PATHCONV=1      # en Git Bash, que no cambie /aws/lambda/... por una ruta de Windows
export BUCKET=${BUCKET:-fuyu-floricola-lake-wladi}
PROCESO=floricola-proceso FUNCION=floricola-operacion TEMA=floricola-alertas REGLA=floricola-fin-de-corrida
ROL_PROCESO=floricola-proceso-sfn ROL_FUNCION=floricola-operacion-lambda ROL_HORARIO=floricola-horario-scheduler
REGISTRO=/aws/lambda/$FUNCION
CUENTA=$(aws sts get-caller-identity --query Account --output text | tr -d '\r')
ARN_FUNCION=arn:aws:lambda:us-east-2:$CUENTA:function:$FUNCION
ARN_PROCESO=arn:aws:states:us-east-2:$CUENTA:stateMachine:$PROCESO
ARN_TEMA=arn:aws:sns:us-east-2:$CUENTA:$TEMA

existe() { "$@" >/dev/null 2>&1; }
insistir() {   # un rol recien creado tarda unos segundos en poder usarse
  for n in 1 2 3 4 5 6; do "$@" >/dev/null && return 0; echo "AWS aun no acepta el rol nuevo; intento $n de 6"; sleep "${ESPERA:-10}"; done
  return 1
}

rol() {   # nombre, servicio que lo usa, politica
  existe aws iam get-role --role-name "$1" || aws iam create-role --role-name "$1" --assume-role-policy-document \
    "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Service\":\"$2\"},\"Action\":\"sts:AssumeRole\"}]}" >/dev/null
  aws iam put-role-policy --role-name "$1" --policy-name permisos --policy-document "file://infra/$3"
}

horario() {   # nombre, cron, entrada, estado
  local accion=create-schedule
  existe aws scheduler get-schedule --name "floricola-$1" && accion=update-schedule
  insistir aws scheduler $accion --name "floricola-$1" --schedule-expression "$2" --schedule-expression-timezone America/Guayaquil \
    --flexible-time-window Mode=OFF --state "$4" \
    --target "{\"Arn\":\"$ARN_FUNCION\",\"RoleArn\":\"arn:aws:iam::$CUENTA:role/$ROL_HORARIO\",\"Input\":\"$3\"}"
  echo "horario floricola-$1: $4"
}
poner_horario() {   # diario|barrido, estado
  case "$1" in
    diario)  horario diario "cron(0 2 * * ? *)" '{\"accion\":\"arrancar\",\"origen\":\"base\"}' "$2" ;;
    barrido) horario barrido "cron(30 * * * ? *)" '{\"accion\":\"barrido\"}' "$2" ;;
    *) echo "horario: diario o barrido"; exit 1 ;;
  esac
}
estado_de() { aws scheduler get-schedule --name "floricola-$1" --query State --output text 2>/dev/null | tr -d '\r' || true; }

permitir() {   # id, servicio, origen: quien puede llamar a la funcion
  aws lambda get-policy --function-name $FUNCION --query Policy --output text 2>/dev/null | grep -q "\"$1\"" ||
    aws lambda add-permission --function-name $FUNCION --statement-id "$1" --action lambda:InvokeFunction --principal "$2" \
      --source-arn "$3" --source-account "$CUENTA" >/dev/null
}

alarma() {   # funcion: si la propia funcion falla, avisa CloudWatch (el correo de la alarma llega en ingles)
  aws cloudwatch put-metric-alarm --alarm-name "floricola-falla-$1" --alarm-description "La funcion $1 fallo. Ver CloudWatch, grupo /aws/lambda/$1" \
    --namespace AWS/Lambda --metric-name Errors --dimensions "Name=FunctionName,Value=$1" --statistic Sum --period 300 --evaluation-periods 1 \
    --threshold 1 --comparison-operator GreaterThanOrEqualToThreshold --treat-missing-data notBreaching --alarm-actions "$ARN_TEMA"
}

crear() {
  local correo=${1:-}
  [[ "$correo" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]] || { echo "Falta el correo: bash infra/desplegar.sh orquestacion <correo>"; exit 1; }
  aws sns create-topic --name $TEMA >/dev/null
  if [ -z "$(aws sns list-subscriptions-by-topic --topic-arn "$ARN_TEMA" --query "Subscriptions[?Endpoint=='$correo'].Endpoint" --output text | tr -d '\r')" ]; then
    aws sns subscribe --topic-arn "$ARN_TEMA" --protocol email --notification-endpoint "$correo" >/dev/null
    echo "AWS envio un correo de confirmacion: hasta aceptarlo no llega ninguna alerta"
  fi
  rol $ROL_FUNCION lambda.amazonaws.com politica-operacion.json
  rol $ROL_PROCESO states.amazonaws.com politica-proceso.json
  rol $ROL_HORARIO scheduler.amazonaws.com politica-horario.json

  existe aws logs create-log-group --log-group-name $REGISTRO || true
  aws logs put-retention-policy --log-group-name $REGISTRO --retention-in-days 30
  mkdir -p salida && rm -f salida/operacion.zip
  (cd lambda/operacion && python -m zipfile -c ../../salida/operacion.zip lambda_function.py)
  local ambiente="Variables={CUBO=$BUCKET,TEMA=$ARN_TEMA,MAQUINA=$ARN_PROCESO}"
  if existe aws lambda get-function --function-name $FUNCION; then
    aws lambda update-function-code --function-name $FUNCION --zip-file fileb://salida/operacion.zip >/dev/null
    aws lambda wait function-updated-v2 --function-name $FUNCION
    aws lambda update-function-configuration --function-name $FUNCION --environment "$ambiente" --timeout 150 --memory-size 256 >/dev/null
  else
    insistir aws lambda create-function --function-name $FUNCION --runtime python3.13 --handler lambda_function.lambda_handler \
      --role "arn:aws:iam::$CUENTA:role/$ROL_FUNCION" --zip-file fileb://salida/operacion.zip --environment "$ambiente" --timeout 150 --memory-size 256
  fi
  aws lambda wait function-updated-v2 --function-name $FUNCION

  if existe aws stepfunctions describe-state-machine --state-machine-arn "$ARN_PROCESO"; then
    aws stepfunctions update-state-machine --state-machine-arn "$ARN_PROCESO" --definition file://infra/proceso.asl.json >/dev/null
  else
    insistir aws stepfunctions create-state-machine --name $PROCESO --type STANDARD --definition file://infra/proceso.asl.json \
      --role-arn "arn:aws:iam::$CUENTA:role/$ROL_PROCESO"
  fi

  aws events put-rule --name $REGLA --event-pattern "{\"source\":[\"aws.states\"],\"detail-type\":[\"Step Functions Execution Status Change\"],\"detail\":{\"stateMachineArn\":[\"$ARN_PROCESO\"],\"status\":[\"SUCCEEDED\",\"FAILED\",\"TIMED_OUT\",\"ABORTED\"]}}" >/dev/null
  permitir fin-de-corrida events.amazonaws.com "arn:aws:events:us-east-2:$CUENTA:rule/$REGLA"
  aws events put-targets --rule $REGLA --targets "Id=operacion,Arn=$ARN_FUNCION" >/dev/null
  alarma $FUNCION; alarma excel-a-csv
  local e; e=$(estado_de diario);  poner_horario diario  "${e:-DISABLED}"      # al volver a desplegar respeta como estaba
  e=$(estado_de barrido); poner_horario barrido "${e:-ENABLED}"
  permitir avisos-del-bucket s3.amazonaws.com "arn:aws:s3:::$BUCKET"
  python infra/avisos_s3.py poner "$ARN_FUNCION"       # al final: desde aqui un Excel nuevo ya arranca el proceso
  echo "Orquestacion lista. No se ejecuto nada."
}

borrar() {
  if [ -n "$(aws stepfunctions list-executions --state-machine-arn "$ARN_PROCESO" --status-filter RUNNING --query 'executions[].name' --output text 2>/dev/null | tr -d '\r')" ]; then
    echo "Hay una corrida en curso. Espera a que termine: si se borra ahora, la base puede quedar encendida"; exit 1
  fi
  python infra/avisos_s3.py quitar                      # primero lo que arranca corridas
  for h in diario barrido; do existe aws scheduler delete-schedule --name floricola-$h || true; done
  existe aws events remove-targets --rule $REGLA --ids operacion || true
  existe aws events delete-rule --name $REGLA || true
  aws cloudwatch delete-alarms --alarm-names floricola-falla-$FUNCION floricola-falla-excel-a-csv
  existe aws stepfunctions delete-state-machine --state-machine-arn "$ARN_PROCESO" || true
  existe aws lambda delete-function --function-name $FUNCION || true
  existe aws logs delete-log-group --log-group-name $REGISTRO || true
  for r in $ROL_PROCESO $ROL_FUNCION $ROL_HORARIO; do
    existe aws iam delete-role-policy --role-name $r --policy-name permisos || true
    existe aws iam delete-role --role-name $r || true
  done
  aws sns delete-topic --topic-arn "$ARN_TEMA"
  aws s3 rm "s3://$BUCKET/control/orquestacion/" --recursive >/dev/null
  echo "Orquestacion borrada. Los jobs, los datos y la funcion excel-a-csv siguen igual."
  echo "Estado de la base: $(aws rds describe-db-instances --db-instance-identifier floricola-db --query 'DBInstances[0].DBInstanceStatus' --output text)"
}

case "${1:-}" in
  crear) crear "${2:-}" ;;
  borrar) borrar ;;
  horario) [[ "${3:-}" == ENABLED || "${3:-}" == DISABLED ]] || { echo "Estado: ENABLED o DISABLED"; exit 1; }; poner_horario "${2:-}" "$3" ;;
  *) echo "Uso: bash infra/orquestacion.sh crear <correo> | borrar | horario diario|barrido ENABLED|DISABLED"; exit 1 ;;
esac
