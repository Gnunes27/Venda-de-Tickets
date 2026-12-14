#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ $# -lt 1 || $# -gt 3 ]]; then
    echo 'Uso: ./scripts/criar_admin.sh email@dominio.com [Nome] [--aws]' >&2
    exit 2
fi
EMAIL=$1
NOME=${2:-Administrador}
COMPOSE=(docker compose)
if [[ "${!#}" == '--aws' ]]; then
    COMPOSE+=( -f compose.aws.yaml )
    [[ $# -eq 2 ]] && NOME=Administrador
fi
"${COMPOSE[@]}" exec grpc python -m backend.manage_admin --email "$EMAIL" --nome "$NOME"
