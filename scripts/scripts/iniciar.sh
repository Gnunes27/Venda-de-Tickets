#!/usr/bin/env bash
# Atalho didático: gera chave de sessão e inicia os dois containers.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -f .env ]]; then
  CHAVE="$(python3 -c 'import secrets;print(secrets.token_hex(32))')"
  printf 'FLASK_SECRET_KEY=%s\nCOOKIE_SECURE=0\n' "$CHAVE" > .env
  chmod 600 .env
  echo 'Arquivo .env criado com uma chave aleatória.'
fi
docker compose up -d --build
docker compose ps
echo 'Acesse http://127.0.0.1:8080/ no computador onde o Docker está instalado.'
