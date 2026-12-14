# Banco de dados SQLite

O banco é criado no container gRPC em `/data/tickets.sqlite3`, dentro do volume Docker `tickets_data`. O volume persiste mesmo quando os containers são recriados.

## Tabelas principais

| Tabela | Conteúdo |
| --- | --- |
| `usuarios` | ID, nome, e-mail, matrícula interna, hash de senha, perfil e primeiro acesso |
| `carteiras` | Saldo em centavos vinculado ao usuário |
| `dias` | Data, prato principal, acompanhamentos, salada, sobremesa, horário, capacidade e publicação |
| `tickets` | Titular, data da refeição, estado, preço, histórico de remarcações, cancelamento e utilização |
| `movimentacoes_carteira` | Histórico dos lançamentos do saldo interno |

Os valores monetários são guardados em **centavos inteiros**. A aplicação limita a capacidade diária e aplica a regra de um ticket válido por aluno e data. Os estados do ticket incluem `ATIVO`, `UTILIZADO` e `CANCELADO`.

## Transações e concorrência

`backend/database.py` abre transações com `BEGIN IMMEDIATE`. Assim, operações como uma compra de vários dias verificam saldo e capacidade e fazem as alterações em conjunto. Em caso de falha, a transação sofre rollback.

## Migração

A inicialização detecta tabelas antigas (`users`, `wallets`, `days`, `wallet_transactions`) e migra nomes e colunas para português sem apagar registros. Antes da migração do esquema legado, salva uma cópia `tickets.antes_migracao.sqlite3` no volume, se ela ainda não existir. **Faça também um backup externo antes de atualizar instalações com dados reais.**

Não use `docker compose down -v`: o `-v` exclui volumes e pode eliminar os dados do SQLite.
