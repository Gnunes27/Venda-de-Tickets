#Servidor gRPC: recebe objetos Protobuf e chama funções de domínio.

import logging
import os
import signal
import threading
import time
from concurrent import futures
import grpc

from . import database as db
from . import domain
from .contracts import tickets_pb2 as pb
from .contracts import tickets_pb2_grpc as api

LOG = logging.getLogger(__name__)


def converter_usuario(user):
    return pb.User(id=user['id'], name=user['name'], email=user['email'],
                   matricula=user['matricula'], role=user['role'])


def converter_ticket(item):
    return pb.Ticket(id=item['id'],date=item['date'],status=item['status'],
                     price_cents=item['price_cents'],created_at=item['created_at'],
                     original_date=item.get('original_date') or item['date'],
                     rescheduled_count=item.get('rescheduled_count',0),
                     cancel_reason=item.get('cancel_reason') or '')


def converter_dia(item):
    return pb.Day(**item)

# Implementação do serviço gRPC, chamando funções de domínio e convertendo para Protobuf.
class TicketService(api.TicketsServiceServicer):

    def executar_operacao(self, context, task):
        try:
            return task()
        except domain.ErroNegocio as error:
            context.abort(getattr(grpc.StatusCode,error.kind,grpc.StatusCode.INVALID_ARGUMENT), error.message)
        except Exception:
            LOG.exception('Falha inesperada no RPC')
            context.abort(grpc.StatusCode.INTERNAL,'Falha interna do servidor.')

    def Register(self, request, context):
        return self.executar_operacao(context,lambda: pb.AuthResult(user=converter_usuario(domain.cadastrar_usuario(
            request.name,request.email,request.matricula,request.password))))

    def Login(self,request,context):
        return self.executar_operacao(context,lambda: pb.AuthResult(user=converter_usuario(domain.autenticar_usuario(
            request.identifier,request.password))))

    def Overview(self,request,context):
        def task():
            o = domain.consultar_resumo(request.user_id)
            return pb.OverviewResult(user=converter_usuario(o['user']),balance_cents=o['balance_cents'],
                  active_tickets=o['active_tickets'],price_cents=o['price_cents'])
        return self.executar_operacao(context,task)

    def ListDays(self,request,context):
        return self.executar_operacao(context,lambda: pb.DaysResult(days=[converter_dia(x) for x in domain.listar_dias(request.user_id)]))

    def MyTickets(self,request,context):
        return self.executar_operacao(context,lambda: pb.TicketsResult(tickets=[converter_ticket(x) for x in domain.listar_meus_tickets(request.user_id)]))

    def Buy(self,request,context):
        def task():
            ticket,consultar_saldo=domain.comprar_ticket(request.user_id,request.date)
            return pb.BuyResult(ticket=converter_ticket(ticket),balance_cents=consultar_saldo)
        return self.executar_operacao(context,task)

    def BuyCart(self, request, context):
        """Recebe a lista Protobuf e chama uma única transação de compra."""
        def task():
            issued, remaining = domain.comprar_carrinho(request.user_id, list(request.dates))
            return pb.BuyCartResult(tickets=[converter_ticket(t) for t in issued],
                                    balance_cents=remaining)
        return self.executar_operacao(context, task)

    def Cancel(self,request,context):
        return self.executar_operacao(context,lambda: pb.BalanceResult(balance_cents=domain.cancelar_ticket(request.user_id,request.ticket_id), message='Ticket cancelado e valor estornado.'))

    def UpdateDay(self,request,context):
        return self.executar_operacao(context,lambda: converter_dia(domain.atualizar_dia(
           request.user_id,request.date,request.principal,request.acompanhamento,request.salada,
           request.sobremesa,request.lunch_time,request.capacity,request.enabled)))

    def AdminDays(self,request,context):
        return self.executar_operacao(context,lambda: pb.DaysResult(
            days=[converter_dia(x) for x in domain.listar_dias_admin(request.user_id)]))

    def UseTicket(self,request,context):
        return self.executar_operacao(context,lambda: converter_ticket(
            domain.utilizar_ticket(request.user_id,request.ticket_id)))

    def AdminStats(self,request,context):
        return self.executar_operacao(context,lambda: pb.StatsResult(**domain.estatisticas_administrativas(request.user_id)))


def iniciar_servidor(port=50051):
    logging.basicConfig(level=logging.INFO)
    db.inicializar_banco()

    def manutencao_periodica():
        while True:
            try:
                domain.regularizar_tickets_nao_utilizados()
            except Exception:
                LOG.exception('Falha na atualização automática da validade dos tickets')
            time.sleep(60)

    threading.Thread(target=manutencao_periodica, daemon=True,
                     name='atualizador-validade').start()
    server=grpc.server(futures.ThreadPoolExecutor(max_workers=20))
    api.add_TicketsServiceServicer_to_server(TicketService(),server)
    server.add_insecure_port(f'0.0.0.0:{port}')
    server.start()
    LOG.info('gRPC iniciado na porta %s',port)
    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        server.stop(grace=5)


if __name__=='__main__':
    iniciar_servidor(int(os.getenv('GRPC_PORT','50051')))
