#!/usr/bin/env bash
# Inicialização local sem configuração manual; use --aws na EC2.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")"

MODO="${1:-}"
case "$MODO" in
    ""|--aws) ;;
    -h|--help)
        echo 'Uso: ./iniciar.sh [--aws]'
        echo 'Sem argumentos: inicia em http://localhost:8080/'
        echo 'Com --aws: inicia na porta local 18080 para o Nginx da EC2.'
        exit 0
        ;;
    *) echo 'Opção inválida. Uso: ./iniciar.sh [--aws]' >&2; exit 2 ;;
esac

if ! command -v docker >/dev/null 2>&1; then
    echo 'Docker não encontrado. Instale Docker Engine/Desktop e Docker Compose v2.' >&2
    exit 1
fi
if ! docker compose version >/dev/null 2>&1; then
    echo 'Docker Compose v2 não encontrado. Instale o plugin do Docker Compose.' >&2
    exit 1
fi

# Em Linux, aceita Docker com permissão do usuário ou via sudo.
DOCKER=(docker)
if ! docker info >/dev/null 2>&1; then
    if command -v sudo >/dev/null 2>&1 && sudo docker info >/dev/null 2>&1; then
        DOCKER=(sudo docker)
    else
        echo 'O Docker não está ativo ou você não tem permissão para acessá-lo.' >&2
        echo 'Inicie o serviço Docker e verifique as permissões do seu usuário.' >&2
        exit 1
    fi
fi

COMPOSE_FILE=compose.yaml
URL=http://localhost:8080/
if [[ "$MODO" == --aws ]]; then
    COMPOSE_FILE=compose.aws.yaml
    URL=https://gnunes.abrdns.com/refeitorio/
fi
if ! "${DOCKER[@]}" compose version >/dev/null 2>&1; then
    echo 'Docker Compose não está disponível com as permissões selecionadas.' >&2
    exit 1
fi
COMPOSE=("${DOCKER[@]}" compose -f "$COMPOSE_FILE")

# O .env não é enviado ao GitHub. A mesma chave é mantida em novas execuções.
umask 077
if [[ ! -f .env ]]; then
    CHAVE="$(od -An -N32 -tx1 /dev/urandom | tr -d '[:space:]')"
    if [[ ${#CHAVE} -ne 64 ]]; then
        echo 'Não foi possível gerar uma chave de sessão segura.' >&2
        exit 1
    fi
    printf 'FLASK_SECRET_KEY=%s\n' "$CHAVE" > .env
    echo 'Chave de sessão criada automaticamente em .env.'
else
    CHAVE="$(sed -n 's/^FLASK_SECRET_KEY=//p' .env | tail -n 1)"
    if [[ -z "$CHAVE" || "$CHAVE" == SUBSTITUA_* ]]; then
        echo 'O arquivo .env existe, mas FLASK_SECRET_KEY está vazia ou é um exemplo.' >&2
        echo 'Remova o .env de exemplo ou defina uma chave forte (não apague a chave de um servidor em uso).' >&2
        exit 1
    fi
    if [[ ${#CHAVE} -lt 32 ]]; then
        echo 'FLASK_SECRET_KEY do .env é muito curta. Configure uma chave com pelo menos 32 caracteres.' >&2
        exit 1
    fi
fi

mostrar_diagnostico() {
    echo ''
    echo 'O início não foi concluído. Estado dos containers:' >&2
    "${COMPOSE[@]}" ps -a >&2 || true
    echo 'Últimas mensagens dos serviços:' >&2
    "${COMPOSE[@]}" logs --tail=35 grpc web >&2 || true
}

printf '\nIniciando Flask e gRPC (%s)...\n' "$COMPOSE_FILE"
# Recria containers antigos/unhealthy, mas PRESERVA o volume SQLite.
if ! "${COMPOSE[@]}" up -d --build --force-recreate; then
    mostrar_diagnostico
    exit 1
fi

# Não declarar sucesso enquanto um serviço estiver iniciando ou unhealthy.
PRONTO=0
for ((tentativa=1; tentativa<=150; tentativa++)); do
    ID_GRPC="$("${COMPOSE[@]}" ps --all --quiet grpc 2>/dev/null || true)"
    ID_WEB="$("${COMPOSE[@]}" ps --all --quiet web 2>/dev/null || true)"
    if [[ -n "$ID_GRPC" && -n "$ID_WEB" ]]; then
        ESTADO_GRPC="$("${DOCKER[@]}" inspect --format='{{.State.Status}}:{{if .State.Health}}{{.State.Health.Status}}{{else}}no-health{{end}}' "$ID_GRPC" 2>/dev/null || true)"
        ESTADO_WEB="$("${DOCKER[@]}" inspect --format='{{.State.Status}}:{{if .State.Health}}{{.State.Health.Status}}{{else}}no-health{{end}}' "$ID_WEB" 2>/dev/null || true)"
        if [[ "$ESTADO_GRPC" == running:healthy && "$ESTADO_WEB" == running:healthy ]]; then
            PRONTO=1
            break
        fi
        if [[ "$ESTADO_GRPC" == *:unhealthy || "$ESTADO_WEB" == *:unhealthy ||
              "$ESTADO_GRPC" == exited:* || "$ESTADO_WEB" == exited:* ||
              "$ESTADO_GRPC" == dead:* || "$ESTADO_WEB" == dead:* ]]; then
            break
        fi
    fi
    sleep 2
done

if [[ "$PRONTO" -ne 1 ]]; then
    mostrar_diagnostico
    exit 1
fi

printf '\nSistema iniciado e verificado com sucesso!\n'
"${COMPOSE[@]}" ps
printf '\nAcesse: %s\n' "$URL"
