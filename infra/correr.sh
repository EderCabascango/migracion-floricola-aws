#!/bin/bash
# Arranca el proceso a mano. Uso: bash infra/correr.sh base|excel
#   base:  enciende RDS, CDC, copia del origen, apaga RDS, silver, gold, conciliacion y borra la copia
#   excel: solo silver y gold; no toca la base
# Si ya hay una corrida, el pedido queda anotado y arranca al terminar.
set -euo pipefail
cd "$(dirname "$0")/.."
export AWS_DEFAULT_REGION=us-east-2
[[ "${1:-}" == base || "${1:-}" == excel ]] || { echo "Uso: bash infra/correr.sh base|excel"; exit 1; }
mkdir -p salida
fallo=$(aws lambda invoke --function-name floricola-operacion --cli-binary-format raw-in-base64-out \
  --payload "{\"accion\":\"arrancar\",\"origen\":\"$1\"}" --query FunctionError --output text salida/respuesta.json | tr -d '\r')
python -c "import json; print(json.load(open('salida/respuesta.json', encoding='utf-8')))"
[ "$fallo" = None ]
