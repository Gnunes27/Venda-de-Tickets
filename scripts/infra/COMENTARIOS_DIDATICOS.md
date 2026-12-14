# Guia de estudo dos comentários (remover somente na etapa final)

**Meta desta versão:** cada função principal contém comentários explicando intenção e regra de negócio. A implementação privilegia clareza, não o menor número de linhas.

1. **O navegador não é confiável.** `frontend/js/tela_inicial.js` recebe dados e exibe botões, mas é `domain.comprar_ticket()` (ou `comprar_carrinho()`) que valida saldo, vagas e o limite individual.
2. **Contrato não é implementação.** `backend/contracts/tickets.proto` descreve os tipos; o código gerado monta os objetos e stubs; `grpc_server.py` implementa os métodos.
3. **Stub.** `http_gateway.py` cria `TicketsServiceStub` e chama RPCs através do canal interno `grpc:50051`.
4. **Atomicidade.** `database.transacao()` usa `BEGIN IMMEDIATE`. `domain.comprar_ticket()` faz três alterações na mesma transação; se uma falhar, tudo será desfeito.
5. **Recarga simulada.** `domain.recarregar_saldo()` valida o valor, credita a carteira e grava o extrato no mesmo commit. Não há cobrança real: é uma simulação para fins acadêmicos.
5b. **Login só lê.** `domain.autenticar_usuario()` não abre transação de escrita; o PBKDF2 é lento de propósito e não pode segurar o lock do SQLite.
5c. **Cardápio automático.** `database.garantir_dias()` gera os próximos dias quando faltam menos de 14 à frente.
6. **Cookies de sessão.** O gateway confere identidade do aluno e não utiliza `user_id` enviado no corpo do navegador.
7. **Uso futuro.** Quando todo o grupo compreender o sistema, reduzam comentários óbvios e mantenham somente as explicações de segurança, negócio e concorrência.
