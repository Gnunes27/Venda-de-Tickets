# Resultado das verificações desta versão

- `PYTHONPATH=. pytest -q tests/test_negocio.py`: **22 testes aprovados**.
- `python -m compileall -q backend tests`: sintaxe aprovada.
- `node --check frontend/js/*.js` (executado individualmente): sintaxe aprovada.
- `protoc --descriptor_set_out` no `tickets.proto`: contrato válido.
- Testes de integração HTTP/gRPC e Docker não foram executados neste ambiente por falta das dependências `Flask` e `grpcio-tools` e do comando Docker.
- O navegador automatizado bloqueou o acesso ao servidor local para inspeção visual; teste também no computador e no celular.

Com Docker disponível, execute `./scripts/testar.sh` para rodar a suíte inteira, incluindo HTTP e gRPC.
