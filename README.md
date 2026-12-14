# Venda de Tickets — IFNMG

Sistema web para gerenciamento de tickets do refeitório do **Instituto Federal do Norte de Minas Gerais (IFNMG) — Campus Januária**, desenvolvido como projeto acadêmico do Bacharelado em Sistemas de Informação, com foco na demonstração de **comunicação entre serviços utilizando gRPC**.

A aplicação permite que alunos consultem o cardápio, comprem antecipadamente tickets para os dias em que pretendem almoçar e acompanhem suas reservas. O sistema também oferece um painel administrativo para gerenciar as refeições, controlar a capacidade diária e registrar a utilização dos tickets.

O projeto separa a interface web das regras de negócio: o **Flask** recebe as solicitações dos navegadores e se comunica com um segundo serviço Python por meio de **gRPC e Protocol Buffers**. Esse serviço valida as operações e armazena os dados no **SQLite**. Os componentes são executados em containers independentes com **Docker Compose**.

## Funcionalidades

- **Cadastro e autenticação:** alunos criam contas com nome, e-mail e senha; o sistema distingue os perfis `ALUNO` e `ADMIN`.
- **Saldo interno:** novas contas de aluno recebem R$ 30,00 para utilização no sistema.
- **Cardápio automático:** refeições definidas por rodízio, com prato, suco e sobremesa, podendo ser alteradas pelo administrador. A tela do aluno exibe o dia atual e até os dois dias úteis seguintes, sem ultrapassar a sexta-feira da mesma semana.
- **Compra antecipada:** seleção de datas, fechamento do pedido e pagamento com saldo interno, respeitando o limite de um ticket por aluno e por dia.
- **Controle de capacidade:** limite padrão de 400 refeições diárias, com verificação de vagas antes da compra.
- **Devolução e estorno:** cancelamento permitido até uma hora antes do almoço, com devolução do valor à carteira.
- **Validação de utilização:** o administrador registra o uso de um ticket pelo seu número, respeitando a data e o horário permitidos.
- **Reagendamento automático:** tickets não utilizados podem ser transferidos para o mesmo dia da semana seguinte; se a transferência não for possível, o valor é estornado.
- **Painel administrativo:** gerenciamento de cardápios, horários, capacidade e utilização de tickets.

## Arquitetura do Sistema

A aplicação utiliza dois serviços Python separados, além de um banco SQLite persistente:

```text
[Navegador — HTML/CSS/JavaScript]
                 |
             HTTP/JSON
                 |
       [Flask — Gateway Web]
                 |
         gRPC / Protobuf
                 |
       [Servidor gRPC — Python]
                 |
        Regras de negócio
                 |
          [Banco SQLite]
```

**Interface web:** apresenta as páginas ao aluno e ao administrador e envia requisições HTTP ao Flask.

**Gateway Flask:** autentica as sessões, verifica os acessos HTTP e converte solicitações JSON em mensagens Protocol Buffers. Ele atua como **cliente gRPC**.

**Servidor gRPC:** implementa o serviço `TicketsService`, com operações de cadastro, login, consulta, compra, devolução, gerenciamento de cardápios e validação dos tickets.

**SQLite:** armazena contas, carteiras, datas de refeição, tickets e movimentações financeiras. O banco utiliza volume persistente do Docker, preservando os registros quando os containers são recriados.

### Exemplo de comunicação gRPC

Ao confirmar uma compra, o navegador envia uma requisição para `POST /api/tickets/checkout`. O Flask constrói uma mensagem `BuyCartRequest` e chama o método remoto `BuyCart` pelo **stub gRPC**. O servidor verifica saldo, vagas, datas e duplicidade de tickets, registra a operação no SQLite e devolve uma resposta `BuyCartResult`.

```text
Aluno confirma a compra
        |
POST /api/tickets/checkout
        |
Flask → BuyCartRequest → gRPC: BuyCart
        |
Validação e transação no SQLite
        |
gRPC: BuyCartResult → Flask → JSON → Navegador
```

O contrato das mensagens e dos métodos está definido no arquivo `backend/contracts/tickets.proto`. Os códigos Python de comunicação são gerados automaticamente a partir desse contrato durante a construção dos containers.

**Importante:** o gRPC realiza a comunicação remota. As regras de saldo, disponibilidade e consistência das compras são implementadas no serviço de negócio e nas transações SQLite.

## Tecnologias Utilizadas

- **Backend:** Python e Flask (gateway HTTP).
- **Comunicação entre serviços:** gRPC, HTTP/2 e Protocol Buffers.
- **Frontend:** HTML5, CSS3 e JavaScript.
- **Banco de dados:** SQLite, com dados persistidos em volume Docker.
- **Infraestrutura:** Docker e Docker Compose.
- **Publicação web (opcional):** Nginx como proxy reverso e HTTPS.

## Como Executar Localmente

**Requisitos:** Docker Engine ou Docker Desktop em execução, Docker Compose v2 e porta `8080` disponível. Não é necessário instalar Python ou SQLite na máquina.

Após clonar ou baixar o repositório, entre na pasta do projeto e execute:

```bash
./iniciar.sh
```

Se o arquivo não tiver permissão de execução, utilize:

```bash
bash iniciar.sh
```

O script cria automaticamente um arquivo `.env` com uma chave de sessão aleatória, constrói as imagens Docker, inicia os serviços e verifica se Flask e gRPC estão saudáveis. A mesma chave e os dados do SQLite são preservados nas próximas execuções.

Acesse a aplicação em **http://localhost:8080/**.

Não existem usuários de demonstração cadastrados automaticamente. Uma conta de aluno pode ser criada diretamente na interface.

### Criar uma conta administrativa

Com a aplicação iniciada, execute:

```bash
./scripts/criar_admin.sh admin@exemplo.com "Administrador"
```

A senha será solicitada no terminal. O formulário público de cadastro cria apenas contas de aluno.

### Testes e comandos úteis

```bash
./scripts/testar.sh             # Executa os testes automatizados

docker compose ps               # Consulta o estado dos containers
docker compose logs -f grpc     # Acompanha os logs do servidor gRPC
docker compose logs -f web      # Acompanha os logs do Flask
docker compose down             # Para os containers sem apagar o banco
```

**Não utilize `docker compose down -v`** se desejar preservar usuários, saldos e tickets: essa opção remove os volumes persistentes.

## Publicação na AWS

O projeto também pode ser executado em uma instância EC2 com Nginx e HTTPS previamente configurados:

```bash
./iniciar.sh --aws
```

Nesse modo, o Flask fica disponível apenas em `127.0.0.1:18080` na instância, enquanto o serviço gRPC permanece acessível somente pela rede interna do Docker. O Nginx pode encaminhar o endereço `/refeitorio/` para o gateway HTTP.

As instruções de implantação, manutenção e backup estão em [docs/operacao.md](docs/operacao.md).

## Garantias e Limitações

- **Separação de responsabilidades:** o navegador acessa o Flask por HTTP; o Flask chama o servidor gRPC por meio de mensagens Protobuf.
- **Consistência das compras:** compras de múltiplos dias são executadas em transações SQLite, evitando registrar apenas parte de um pedido.
- **Controle de acesso:** operações administrativas são restritas a usuários com perfil `ADMIN`.
- **Persistência:** o banco e a chave de sessão não são apagados em reinicializações comuns.
- **Pagamento:** o projeto utiliza **saldo interno**. Pix e cartão não possuem integração financeira real.
- **Cardápio:** o rodízio automático serve como programação do sistema e não corresponde necessariamente às refeições servidas pelo refeitório.
- **Segurança de implantação:** o acesso HTTPS é fornecido pelo Nginx na publicação externa; o canal gRPC entre containers não utiliza TLS e **não deve ser exposto diretamente à internet**.


---

**IFNMG — Campus Januária | Bacharelado em Sistemas de Informação**
