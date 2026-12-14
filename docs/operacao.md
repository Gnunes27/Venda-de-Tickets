# Instalação e operação

## Iniciar em uma máquina local

Pré-requisitos: Docker Engine ou Docker Desktop iniciado, Docker Compose v2 e porta 8080 livre.

```bash
./iniciar.sh
```

O script gera um `.env` privado com chave de sessão persistente, recria os containers e aguarda os healthchecks de Flask e gRPC. A aplicação abre em <http://localhost:8080/>. Não é necessário instalar Python na máquina.

Para criar uma conta administrativa (sem contas pré-cadastradas):

```bash
./scripts/criar_admin.sh admin@exemplo.com "Administrador"
```

A senha é solicitada interativamente. Alunos cadastram contas pela interface web.

## AWS

Na EC2, configure Nginx e HTTPS para encaminhar `/refeitorio/` a `http://127.0.0.1:18080/`, incluindo `X-Forwarded-Prefix: /refeitorio`. Depois execute:

```bash
./iniciar.sh --aws
```

O Docker publica o Flask apenas no loopback da EC2; a porta gRPC permanece privada. Preserve o `.env` e o volume SQLite ao atualizar.

## Diagnóstico

```bash
docker compose ps -a
docker compose logs --tail=100 grpc web
./scripts/testar.sh
```

Se o script principal falhar no início, ele já mostra o estado e os logs dos dois serviços. Os testes usam bancos SQLite temporários.

## Parar sem apagar dados

```bash
docker compose down
```

Nunca use `down -v` se quiser preservar os tickets, os usuários e os saldos.
