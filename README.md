# Venda de Tickets — IFNMG

Aplicação web para consulta de cardápio, compra e devolução de tickets do refeitório e administração da capacidade diária. O navegador se comunica com o **Flask (HTTP/JSON)**, que chama o serviço de regras de negócio via **gRPC/Protocol Buffers**. O serviço persiste os dados em **SQLite**.

## Executar localmente

**Pré-requisitos:** Docker Engine com o plugin Docker Compose e porta local `8080` livre. Não é necessário instalar Python, Flask ou SQLite no computador.

Clone o repositório e, dentro da pasta do projeto, execute:

```bash
./iniciar.sh
```

Abra **http://localhost:8080/**.

O script gera automaticamente uma **chave de sessão aleatória e persistente** em `.env` (ignorado pelo Git), constrói os containers e inicia o banco. Não há contas pré-cadastradas: alunos podem criar uma conta pelo site.

> Se os arquivos perderem permissão de execução ao serem copiados, utilize `bash iniciar.sh`. Não execute `docker compose down -v`: isso remove o volume do banco.

### Criar o primeiro administrador

Com os containers iniciados, execute:

```bash
./scripts/criar_admin.sh admin@exemplo.com "Administrador"
```

A senha é solicitada no próprio terminal e **não é salva no código-fonte**. O cadastro público só cria contas `ALUNO`; o comando acima é o caminho previsto para contas `ADMIN`.

### Comandos úteis

```bash
./iniciar.sh                    # inicia ou atualiza localmente
./scripts/testar.sh            # testes automatizados em containers
./iniciar.sh --aws              # mesma aplicação com o compose da EC2

docker compose ps              # situação dos serviços locais
docker compose logs -f grpc     # logs gRPC
docker compose logs -f web      # logs Flask
docker compose down            # para sem apagar o banco
```

## Funcionalidades

- Cadastro e login com e-mail e senha; matrícula gerada internamente.
- Saldo inicial de **R$ 30,00**, liberado uma vez para novas contas de aluno.
- Cardápio automático por rodízio, editável pelo administrador, com prato, suco e sobremesa.
- Cardápio visível da data atual e até dois dias úteis seguintes **na mesma semana**; na quinta-feira aparecem quinta e sexta e na sexta-feira, somente sexta.
- Compra antecipada de até cinco datas por carrinho, com limite de **um ticket por pessoa/dia** e **400 refeições/dia**.
- Prazo de compra e devolução até **uma hora antes do almoço**; devolução com estorno ao saldo interno.
- Validação de uso pelo administrador, mediante o número do ticket e dentro do horário permitido.
- Ticket não utilizado reagendado automaticamente para a mesma data da semana seguinte; caso não haja vaga ou o aluno já possua outro ticket, o saldo é estornado.
- Painel administrativo para cardápios, horários, capacidade e confirmação de utilização.

**Limitação:** compras utilizam exclusivamente **saldo interno**. Pix e cartão não estão integrados. O rodízio automático de refeições não representa necessariamente o cardápio real do refeitório.

## Estrutura do repositório

```text
.
├── iniciar.sh                 # único comando necessário para iniciar localmente
├── backend/
│   ├── database.py            # SQLite e migração automática do esquema
│   ├── domain.py              # regras de negócio e transações
│   ├── grpc_server.py         # serviço gRPC
│   ├── http_gateway.py        # API HTTP, sessões e páginas
│   ├── manage_admin.py        # cadastro seguro de administrador
│   ├── auditar_perfis.py      # auditoria de permissões
│   └── contracts/tickets.proto
├── frontend/                  # HTML, CSS, JavaScript e imagens
├── scripts/                   # inicialização, testes e criação de administrador
├── tests/                     # testes de negócio, API, gRPC e migração
├── docs/                      # documentação técnica
├── compose.yaml               # uso local
├── compose.aws.yaml           # uso em EC2 com Nginx no host
├── Dockerfile
└── requirements.txt
```

Os arquivos `*_pb2.py` são **gerados durante o build Docker** a partir de `tickets.proto` e não devem ser versionados.

## Dados e compatibilidade

O banco fica no volume Docker `tickets_data` (arquivo `/data/tickets.sqlite3`). Suas tabelas e colunas têm nomes em português: `usuarios`, `carteiras`, `dias`, `tickets`, `movimentacoes_carteira`.

**Atualizações a partir de versões anteriores:** a inicialização detecta tabelas antigas em inglês e as renomeia no SQLite, preservando contas, saldos, tickets, históricos e IDs. Antes da primeira migração, cria automaticamente `tickets.antes_migracao.sqlite3` no volume. Faça também um backup externo antes de atualizar a produção. Não apague o volume.

Os nomes do **contrato Protobuf e das respostas HTTP/JSON** foram preservados para compatibilidade com as páginas e clientes existentes; a tradução se aplica ao banco e às consultas SQL.

## Publicação na AWS

O arquivo `compose.aws.yaml` disponibiliza o Flask **apenas em `127.0.0.1:18080`** da EC2; o gRPC fica na rede interna Docker. No Nginx já instalado no servidor, a rota `/refeitorio/` deve encaminhar para `http://127.0.0.1:18080/`, enviando também os cabeçalhos `X-Forwarded-*` e `X-Forwarded-Prefix: /refeitorio`.

Na EC2, com domínio/HTTPS e Nginx previamente configurados:

```bash
./iniciar.sh --aws
```

Para criar o administrador na instalação AWS:

```bash
./scripts/criar_admin.sh admin@exemplo.com "Administrador" --aws
```

**Produção:** publique apenas as portas 80/443 do Nginx, proteja SSH, mantenha backups, configure domínio e certificado HTTPS. O Compose da AWS ativa cookies seguros; **não** exponha 50051, 8080, 18080 ou o arquivo SQLite à internet.

## Documentação

- [Arquitetura, comunicação e autenticação](docs/arquitetura.md)
- [Modelo de dados, migração e transações](docs/banco-de-dados.md)
- [Operação, backup e publicação](docs/operacao.md)

## Testes

Execute após iniciar a aplicação:

```bash
./scripts/testar.sh
```

Os testes utilizam arquivos SQLite temporários e não modificam o banco da aplicação.

## Segurança e uso

O navegador não decide preço, saldo, limite de vagas ou permissão administrativa: as regras são aplicadas pelo servidor gRPC. O Flask protege as sessões com chave secreta e exige token CSRF em operações de alteração. Antes de colocar o sistema em operação real, valide as políticas de acesso e crédito inicial com o responsável pelo refeitório e atualize os cardápios efetivos.
