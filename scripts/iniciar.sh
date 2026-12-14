#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v docker >/dev/null 2>&1 || ! docker compose version >/dev/null 2>&1; then
    echo 'Instale Docker Engine e Docker Compose (plugin) antes de iniciar.' >&2
    exit 1
fi

COMPOSE=(docker compose)
MODO=local
case "${1:-}" in
    '') ;;
    --aws) MODO=aws; COMPOSE+=( -f compose.aws.yaml ) ;;
    *) echo 'Uso: ./iniciar.sh [--aws]' >&2; exit 2 ;;
esac

if [[ ! -f .env ]]; then
    umask 077
    CHAVE="$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')"
    [[ ${#CHAVE} -eq 64 ]] || { echo 'Falha ao gerar chave de sessão.' >&2; exit 1; }
    printf 'FLASK_SECRET_KEY=%s\nCOOKIE_SECURE=%s\n' "$CHAVE" "$([[ "$MODO" == aws ]] && echo 1 || echo 0)" > .env
    echo 'Configuração local .env criada automaticamente.'
fi

CHAVE_CONFIGURADA="$(sed -n 's/^FLASK_SECRET_KEY=//p' .env | head -n 1)"
if [[ ${#CHAVE_CONFIGURADA} -lt 32 || "$CHAVE_CONFIGURADA" == SUBSTITUA_* ]]; then
    echo 'FLASK_SECRET_KEY ausente ou inválida no .env. Utilize uma chave aleatória forte.' >&2
    exit 1
fi

if ! docker info >/dev/null 2>&1; then
    echo 'Docker indisponível para este usuário. Verifique o serviço e as permissões do Docker.' >&2
    exit 1
fi

"${COMPOSE[@]}" up -d --build
"${COMPOSE[@]}" ps
if [[ "$MODO" == aws ]]; then
    echo 'Servidor AWS iniciado. Confira o Nginx: https://gnunes.abrdns.com/refeitorio/'
else
    echo 'Abra http://localhost:8080/ no navegador.'
fi
