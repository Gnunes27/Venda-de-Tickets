# Arquitetura e comunicação

## Componentes

```text
Navegador (HTML/CSS/JavaScript)
           │  HTTPS + JSON
           ▼
Nginx (apenas na AWS, no host)
           │  HTTP local
           ▼
Flask / Waitress (container web)
           │  gRPC + Protocol Buffers
           ▼
Serviço de tickets (container grpc)
           │  transações SQL
           ▼
SQLite (volume Docker persistente)
```

Em execução local, o navegador se conecta diretamente ao Flask em `localhost:8080`, sem Nginx. A rede interna Docker isola a porta gRPC. O contrato `backend/contracts/tickets.proto` define solicitações, respostas e os métodos RPC.

## Exemplo: finalização de compra

1. O aluno seleciona datas e clica em **Finalizar**.
2. O navegador realiza `POST /api/tickets/checkout` com token CSRF.
3. O Flask obtém o ID da sessão e chama `BuyCart` pelo stub gRPC.
4. O serviço consulta a carteira e os tickets no SQLite. Verifica preço, saldo, prazo, duplicidade e capacidade de todas as datas em **uma transação**.
5. Se alguma condição falhar, a transação é revertida. Se todas forem válidas, os tickets e o débito são persistidos juntos.
6. O resultado retorna pelo gRPC; o Flask converte a resposta para JSON e o navegador exibe o resultado.

## Métodos gRPC

| Método | Finalidade |
|---|---|
| `Register`, `Login` | Cadastro e autenticação |
| `Overview` | Perfil, saldo e total de tickets ativos |
| `ListDays`, `AdminDays` | Cardápios e disponibilidade |
| `MyTickets` | Tickets do usuário autenticado |
| `Buy`, `BuyCart` | Compra individual e de várias datas |
| `Cancel` | Devolução e estorno |
| `UpdateDay` | Alteração administrativa de cardápio/capacidade |
| `UseTicket` | Registro administrativo da utilização |
| `AdminStats` | Estatísticas do painel |

## Segurança

- Cadastro público cria apenas perfil `ALUNO`. Conta `ADMIN` é criada pelo utilitário do servidor.
- A cada solicitação administrativa, o Flask consulta o perfil atualizado pelo gRPC; o serviço também verifica a autorização. Modificar uma sessão antiga não altera a permissão do banco.
- Senhas usam PBKDF2 com salt aleatório; a chave do cookie de sessão é armazenada exclusivamente no arquivo local `.env`.
- Operações `POST`, `PUT`, `PATCH` e `DELETE` na API exigem token CSRF.
- Compras e devoluções são transacionais: o navegador nunca altera saldos diretamente.
- A validação de consumo usa o número do ticket informado por um administrador. Não existe leitura de QR Code nem verificação automática de presença física.

Os campos da API HTTP e do contrato `.proto` continuam em inglês por compatibilidade; os identificadores SQL foram traduzidos para português.
