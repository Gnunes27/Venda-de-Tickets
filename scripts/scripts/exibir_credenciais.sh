#!/usr/bin/env bash
# Lista somente as contas e a senha criadas no primeiro boot, para demonstração local.
set -euo pipefail
cd "$(dirname "$0")/.."
cat <<'TXT'
Usuários iniciais (se o banco estava vazio):
Ana Clara Souza       | 20260001 | ana.souza@exemplo.test
Bruno Henrique Lima   | 20260002 | bruno.lima@exemplo.test
Camila Oliveira Santos| 20260003 | camila.santos@exemplo.test
Diego Martins Rocha   | 20260004 | diego.rocha@exemplo.test
Elisa Fernandes Costa (ADMIN) | 20260005 | elisa.costa@exemplo.test
TXT
if [[ -f .env ]] && grep -q '^DEMO_PASSWORD=.' .env; then
  echo 'A senha dos usuários de teste está definida na variável DEMO_PASSWORD do .env.'
else
  printf 'Senha compartilhada de demonstração: '
  docker compose exec -T grpc cat /data/senha-demo.txt
fi
