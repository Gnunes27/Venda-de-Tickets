# Arquitetura e gRPC

O sistema contém dois serviços Python executados em containers Docker:

```text
Navegador -- HTTP/JSON --> Flask (web) -- gRPC/Protobuf --> serviço grpc --> SQLite
```

Na AWS, o Nginx recebe o HTTPS em `/refeitorio/` e encaminha o tráfego ao gateway Flask em `127.0.0.1:18080`. Localmente, o Flask está disponível apenas em `127.0.0.1:8080`. A porta gRPC `50051` não é publicada no host, ficando na rede interna Docker.

## Arquivos principais

- `frontend/`: páginas HTML, CSS, JavaScript e imagens.
- `backend/http_gateway.py`: autenticação HTTP, sessão, proteção CSRF, transformação de requisições JSON em Protobuf e tradução de respostas.
- `backend/contracts/tickets.proto`: contrato dos métodos remotos e mensagens. O Docker gera automaticamente `tickets_pb2.py` e `tickets_pb2_grpc.py` durante o build.
- `backend/grpc_server.py`: implementação de `TicketsService` e mapeamento de erros de domínio para códigos gRPC.
- `backend/domain.py`: regras de compra, cancelamento, cardápio, saldo, validação de uso e autorização.
- `backend/database.py`: armazenamento e migrações SQLite.

## Métodos gRPC

O contrato expõe 12 métodos unary-unary (uma requisição e uma resposta): `Register`, `Login`, `Overview`, `ListDays`, `MyTickets`, `Buy`, `BuyCart`, `Cancel`, `UpdateDay`, `AdminStats`, `AdminDays` e `UseTicket`.

### Fluxo da compra

1. O aluno seleciona datas e confirma o pagamento com saldo interno.
2. O JavaScript envia HTTP `POST /api/tickets/checkout` ao Flask.
3. O Flask autentica a sessão e cria um `BuyCartRequest` com as datas e ID do aluno.
4. O stub gRPC chama `BuyCart` no segundo container.
5. `domain.comprar_carrinho` valida os dias, as vagas e o saldo, registrando os tickets em uma transação SQLite.
6. O resultado volta em `BuyCartResult`. O Flask devolve JSON ao navegador.

O gRPC cuida da comunicação remota; **a consistência dos dados é responsabilidade das regras de negócio e das transações SQLite**, não do protocolo.

## Segurança

O Flask possui sessão assinada por `FLASK_SECRET_KEY` e proteção CSRF. Os papéis `ALUNO` e `ADMIN` são verificados pelo serviço. O gRPC interno usa `insecure_channel`, pois a comunicação acontece na rede privada do Docker; na implantação pública, o HTTPS é terminado pelo Nginx. Não publique a porta 50051 na internet.
