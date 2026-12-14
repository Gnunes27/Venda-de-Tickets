# Operação e manutenção

## Primeira execução no computador local

Requisitos: Docker Engine, Compose plugin e porta 8080 disponível.

```bash
./iniciar.sh
```

O script cria `.env` com uma chave criptograficamente aleatória de 32 bytes (hexadecimal), com permissão restrita, apenas quando ainda não existe. O arquivo é mantido em reinicializações. O Docker prepara o SQLite automaticamente.

Abra `http://localhost:8080/` e crie uma conta de aluno. Para criar uma conta administrativa, execute:

```bash
./scripts/criar_admin.sh admin@exemplo.com "Administrador"
```

A senha será solicitada de forma interativa. Não compartilhe o `.env` nem registre senhas no repositório.

## Status, testes e logs

```bash
docker compose ps
./scripts/testar.sh
docker compose logs --tail=100 grpc
docker compose logs --tail=100 web
docker compose down
```

**Nunca use `docker compose down -v` em instalações com dados a preservar.** O banco é mantido no volume nomeado `tickets_data`.

## Backup consistente

```bash
mkdir -p backups
docker compose exec -T grpc python -c "import sqlite3; origem=sqlite3.connect('/data/tickets.sqlite3'); destino=sqlite3.connect('/data/backup.sqlite3'); origem.backup(destino); destino.close(); origem.close()"
docker compose cp grpc:/data/backup.sqlite3 ./backups/backup.sqlite3
```

Guarde a cópia fora do servidor, com acesso restrito. Para restaurar, planeje uma janela de manutenção, pare o serviço gRPC e substitua o arquivo do volume com permissões apropriadas. Os backups podem conter dados pessoais e hashes de senha.

## Publicação em EC2 com Nginx no host

A EC2 deve ter Docker e Compose instalados, e o domínio configurado no Nginx com HTTPS. Execute na pasta do projeto:

```bash
./iniciar.sh --aws
```

O arquivo `compose.aws.yaml` publica o Flask **apenas em `127.0.0.1:18080`**. Adicione as seguintes diretivas no `server` HTTPS do Nginx que atende o seu domínio, sem substituir as rotas dos outros serviços:

```nginx
location = /refeitorio { return 301 /refeitorio/; }

location /refeitorio/ {
    proxy_pass http://127.0.0.1:18080/;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-Host $host;
    proxy_set_header X-Forwarded-Prefix /refeitorio;
}
```

Confira a configuração antes de recarregar:

```bash
sudo nginx -t && sudo systemctl reload nginx
curl -IL https://gnunes.abrdns.com/refeitorio/
```

Se o Nginx responder `502`, execute `docker compose -f compose.aws.yaml ps` e `curl -I http://127.0.0.1:18080/index.html`. O endereço de upstream deve ser **18080**, não a porta 8080 interna do container.

## Atualização do código

Faça backup externo antes de atualizar. Preserve o `.env` e o volume SQLite. Depois de copiar as mudanças:

```bash
./iniciar.sh              # local
# ou
./iniciar.sh --aws        # EC2
```

O backend verifica automaticamente a necessidade de migração do esquema. Consulte `docs/banco-de-dados.md` para detalhes.
