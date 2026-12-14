#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Todos os testes usam bancos SQLite temporários; os dados da aplicação não mudam.
if [[ ! -f .env ]]; then
    echo 'Execute ./iniciar.sh antes de executar os testes.' >&2
    exit 1
fi
docker compose run --build --rm grpc python -m pytest -q tests
