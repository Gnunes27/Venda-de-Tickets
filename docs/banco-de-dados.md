# Modelo de dados SQLite

## Tabelas

| Tabela | Finalidade | Campos principais |
|---|---|---|
| `usuarios` | Contas e permissões | `id`, `nome`, `email`, `matricula`, `senha_hash`, `perfil`, `primeiro_login_em` |
| `carteiras` | Saldo de cada usuário | `usuario_id`, `saldo_centavos` |
| `dias` | Cardápio e capacidade | `data`, `principal`, `acompanhamento`, `salada`, `sobremesa`, `horario_almoco`, `capacidade`, `ativo`, `publicado` |
| `tickets` | Compra e utilização da refeição | `id`, `usuario_id`, `data_refeicao`, `situacao`, `preco_centavos`, `criado_em`, `cancelado_em`, `data_original`, `quantidade_remarcacoes`, `motivo_cancelamento`, `utilizado_em` |
| `movimentacoes_carteira` | Histórico financeiro | `id`, `usuario_id`, `tipo`, `valor_centavos`, `ticket_id`, `criado_em` |

Valores monetários são armazenados **em centavos inteiros**, evitando arredondamento de ponto flutuante. Datas de refeições são textos no formato ISO `AAAA-MM-DD`. O horário do almoço usa `HH:MM`. Os cálculos de prazo utilizam `America/Sao_Paulo`.

## Relacionamentos

- `usuarios.id` → `carteiras.usuario_id` (uma carteira por pessoa).
- `usuarios.id` → `tickets.usuario_id` (vários tickets por pessoa).
- `dias.data` → `tickets.data_refeicao` (várias compras por dia).
- `usuarios.id` → `movimentacoes_carteira.usuario_id`.
- `tickets.id` → `movimentacoes_carteira.ticket_id` (opcional).

O índice único parcial `indice_ticket_unico` impede mais de um ticket **ATIVO** ou **UTILIZADO** para o mesmo usuário e data. Um ticket **CANCELADO** não bloqueia nova compra. As transações usam `BEGIN IMMEDIATE` para serializar gravações de saldo e ocupação.

## Estados dos tickets

- `ATIVO`: comprado e ainda não utilizado; pode ser devolvido dentro do prazo.
- `UTILIZADO`: consumo registrado pelo administrador no dia e horário permitidos.
- `CANCELADO`: ticket devolvido ou reagendamento impossível, com estorno registrado.

Após a data de refeição, um ticket ativo é reagendado para a mesma data da semana seguinte. Se isso causaria conflito com outro ticket, excederia a capacidade ou o refeitório estivesse fechado, é cancelado com estorno, dentro da mesma transação. A rotina é idempotente.

## Migração automática de bancos antigos

O arquivo `backend/database.py` detecta esquemas da versão anterior (`users`, `wallets`, `days`, `tickets`, `wallet_transactions`). Ele cria uma cópia SQLite **antes de migrar** no arquivo `tickets.antes_migracao.sqlite3`, no mesmo volume, e aplica `ALTER TABLE ... RENAME TO` e `RENAME COLUMN` dentro de uma transação. Assim mantém usuários, senhas com hash, tickets, carteiras, movimentações, IDs, chaves estrangeiras e índices.

As migrações são idempotentes: reiniciar a aplicação não recria os dados nem adiciona saldo aos usuários que já possuem movimentações. Se o banco apresentar simultaneamente duas tabelas conflitantes, a migração é interrompida sem mesclar os dados automaticamente.

**Antes de atualizar a produção, gere um backup externo.** Uma cópia dentro do mesmo volume não substitui um backup armazenado fora do servidor.
