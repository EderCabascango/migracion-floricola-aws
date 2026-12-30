#!/bin/bash
# Corre desde AWS CloudShell (us-east-2) un script que cambia la base. Pide la clave con entrada oculta.
# Por defecto recarga las cuatro tablas de cosecha. Para los precios:
#   PAQUETE=s3://fuyu-floricola-lake-wladi/scripts/precios/precios.zip SCRIPT=sql/actualizar_precios.py bash recargar_cloudshell.sh [--volver]
# Abre el puerto 5432 solo para la IP de esta sesion y lo cierra siempre al salir.
set -uo pipefail
export AWS_DEFAULT_REGION=us-east-2 AWS_PAGER=""
PAQUETE=${PAQUETE:-s3://fuyu-floricola-lake-wladi/scripts/recarga/recarga.zip}
SCRIPT=${SCRIPT:-sql/recargar_cosecha.py}
MARCA="recarga-cloudshell-$$-$RANDOM"   # identifica la regla de esta corrida
SG="" TMP=$(mktemp -d)

reglas() {
  aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$SG" \
    --query "SecurityGroupRules[?Description=='$MARCA'].SecurityGroupRuleId" --output text
}

cerrar() {
  local codigo=$? ids i
  trap '' INT TERM HUP
  trap - EXIT
  rm -rf "$TMP"
  if [ -n "$SG" ]; then
    for i in 1 2 3; do
      if ids=$(reglas); then
        [ -z "$ids" ] && { echo "PUERTO CERRADO: la regla de esta sesion ya no existe."; exit "$codigo"; }
        aws ec2 revoke-security-group-ingress --group-id "$SG" --security-group-rule-ids $ids >/dev/null
      fi
      sleep 2
    done
    ids=$(reglas) && [ -z "$ids" ] && { echo "PUERTO CERRADO: la regla de esta sesion ya no existe."; exit "$codigo"; }
    echo "ATENCION: no se pudo comprobar el cierre del puerto. Avisa a Claude ahora."
    exit 1
  fi
  exit "$codigo"
}
trap cerrar EXIT
trap 'exit 130' INT TERM HUP
fallo() { echo "ERROR: $1. No se cambio ningun dato."; exit 1; }

echo "1/4 Abriendo el puerto solo para esta sesion"
read -r HOST GRUPO < <(aws rds describe-db-instances --db-instance-identifier floricola-db \
  --query 'DBInstances[0].[Endpoint.Address,VpcSecurityGroups[0].VpcSecurityGroupId]' --output text)
[ -n "${GRUPO:-}" ] || fallo "no se encontro la base"
IP=$(curl -fsS -m 10 https://checkip.amazonaws.com) || fallo "no se pudo leer la IP"
[[ $IP =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || fallo "la IP no es valida"
SG=$GRUPO
aws ec2 authorize-security-group-ingress --group-id "$SG" --ip-permissions \
  "IpProtocol=tcp,FromPort=5432,ToPort=5432,IpRanges=[{CidrIp=$IP/32,Description=$MARCA}]" >/dev/null || fallo "no se pudo abrir el puerto"

echo "2/4 Descargando los datos y preparando Python"
aws s3 cp "$PAQUETE" "$TMP/recarga.zip" --only-show-errors || fallo "no se pudo descargar el paquete"
python3 -m zipfile -e "$TMP/recarga.zip" "$TMP" || fallo "no se pudo abrir el paquete"
PY=python3
if ! python3 -c "import psycopg2" 2>/dev/null; then
  python3 -m venv "$TMP/venv" && "$TMP/venv/bin/pip" install -q --disable-pip-version-check psycopg2-binary || fallo "no se pudo instalar psycopg2"
  PY="$TMP/venv/bin/python"
fi

echo "3/4 Probando la conexion a la base"
for i in 1 2 3 4 5 6; do
  timeout 5 bash -c "exec 3<>/dev/tcp/$HOST/5432" 2>/dev/null && break
  [ "$i" = 6 ] && fallo "la base no responde en el puerto 5432"
  sleep 3
done
echo "    La base responde."

echo "4/4 Ejecutando $SCRIPT"
"$PY" "$TMP/$SCRIPT" "$@"
