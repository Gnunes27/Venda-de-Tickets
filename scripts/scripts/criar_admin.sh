#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSE=(docker compose)
ARGS=()
for arg in "$@"; do
    if [[ "$arg" == '--aws' ]]; then
        COMPOSE+=( -f compose.aws.yaml )
    else
        ARGS+=( "$arg" )
    fi
done
if [[ ${#ARGS[@]} -lt 1 || ${#ARGS[@]} -gt 2 ]]; then
    echo 'Uso: ./scripts/criar_admin.sh email@dominio.com [Nome] [--aws]' >&2
    exit 2
fi
EMAIL=${ARGS[0]}
NOME=${ARGS[1]:-Administrador}
# -u appuser: o banco pertence ao usuário sem privilégios do container; executar como
# root poderia criar arquivos (-wal/-shm, cópia de migração) inacessíveis ao serviço.
"${COMPOSE[@]}" exec -u appuser grpc python -m backend.manage_admin --email "$EMAIL" --nome "$NOME"
