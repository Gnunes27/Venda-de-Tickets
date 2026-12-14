"""Teste real do canal gRPC: o stub gerado chama a implementação do servidor."""
from concurrent import futures
from datetime import datetime, timedelta, time
from backend import domain
import grpc
from backend import database
from backend.grpc_server import TicketService
from backend.contracts import tickets_pb2 as pb, tickets_pb2_grpc as stubs


def test_grpc_real_com_proto(tmp_path,monkeypatch):
    monkeypatch.setattr(database,'CAMINHO_BANCO',str(tmp_path/'grpc.sqlite3'))
    today=database.agora_local().date()
    monday=today+timedelta(days=(7-today.weekday())%7)
    morning=datetime.combine(monday,time(8,0),tzinfo=database.FUSO)
    monkeypatch.setattr(database,'agora_local',lambda:morning)
    monkeypatch.setattr(domain,'agora_local',lambda:morning)
    database.inicializar_banco()
    server=grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    stubs.add_TicketsServiceServicer_to_server(TicketService(),server)
    port=server.add_insecure_port('127.0.0.1:0')
    server.start()
    try:
        with grpc.insecure_channel(f'127.0.0.1:{port}') as channel:
            stub=stubs.TicketsServiceStub(channel)
            assert not hasattr(stub, 'Deposit')
            created=stub.Register(pb.RegisterRequest(name='Joao Exemplo',email='joao@teste.local',matricula='ALU0123',password='senha123456'))
            logged=stub.Login(pb.LoginRequest(identifier='ALU0123',password='senha123456'))
            assert logged.user.id==created.user.id
            assert created.user.role=='ALUNO' and logged.user.role=='ALUNO'
            try:
                stub.AdminStats(pb.UserRequest(user_id=created.user.id))
            except grpc.RpcError as exc:
                assert exc.code() == grpc.StatusCode.PERMISSION_DENIED
            else:
                raise AssertionError('Aluno não pode consultar estatísticas administrativas')
            account=pb.UserRequest(user_id=logged.user.id)
            overview=stub.Overview(account)
            assert overview.balance_cents==3000
            assert not hasattr(stub, 'AddBalance')
            days=stub.ListDays(account).days
            assert len(days)>0
            date=next(d.date for d in days if d.available)
            buy=stub.Buy(pb.BuyRequest(user_id=logged.user.id,date=date))
            assert buy.balance_cents==2500
            assert stub.Cancel(pb.CancelRequest(user_id=logged.user.id,ticket_id=buy.ticket.id)).balance_cents==3000
            # Novo RPC: uma chamada transporta quatro datas e confirma o conjunto inteiro.
            all_dates=[d.date for d in days if d.available][:4]
            cart=stub.BuyCart(pb.BuyCartRequest(user_id=logged.user.id,dates=all_dates))
            assert len(cart.tickets)==4
            assert cart.balance_cents==1000
    finally:
        server.stop(grace=1).wait()
