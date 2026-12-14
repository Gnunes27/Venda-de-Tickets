"""Gateway Flask: traduz HTTP/JSON do navegador em chamadas gRPC.

O navegador NÃO precisa conhecer Protobuf: ele usa fetch('api/...').
Apenas o gateway conhece o Stub gerado. A lógica sensível fica no serviço gRPC.
"""
import os
import secrets
from functools import wraps
from pathlib import Path

import grpc
from flask import Flask, jsonify, redirect, request, send_from_directory, session, render_template_string, url_for
from werkzeug.middleware.proxy_fix import ProxyFix
from .contracts import tickets_pb2 as pb
from .contracts import tickets_pb2_grpc as api

DIRETORIO_FRONTEND=Path(__file__).resolve().parents[1]/'frontend'
ERROS_HTTP={
    grpc.StatusCode.INVALID_ARGUMENT:400,
    grpc.StatusCode.UNAUTHENTICATED:401,
    grpc.StatusCode.PERMISSION_DENIED:403,
    grpc.StatusCode.NOT_FOUND:404,
    grpc.StatusCode.ALREADY_EXISTS:409,
    grpc.StatusCode.FAILED_PRECONDITION:409,
    grpc.StatusCode.RESOURCE_EXHAUSTED:409,
    grpc.StatusCode.UNAVAILABLE:503,
    grpc.StatusCode.DEADLINE_EXCEEDED:503,
}


def create_app(stub_override=None, secret_key=None):
    app=Flask(__name__,static_folder=None)
    # O Nginx publica o Flask sob /refeitorio, removendo o prefixo no proxy_pass.
    # ProxyFix permite que url_for gere links com esse prefixo e respeite HTTPS.
    # Confie neste cabeçalho somente quando a aplicação estiver atrás do proxy conhecido.
    app.wsgi_app=ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)
    app.secret_key=secret_key or os.environ.get('FLASK_SECRET_KEY')
    if not app.secret_key or str(app.secret_key).startswith('SUBSTITUA_'):
        raise RuntimeError('Defina FLASK_SECRET_KEY no arquivo .env antes de iniciar.')
    app.config.update(
        MAX_CONTENT_LENGTH=16*1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_NAME='ifnmg_tickets_session',
        SESSION_COOKIE_PATH=os.getenv('SESSION_COOKIE_PATH', '/'),
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.getenv('COOKIE_SECURE','0')=='1',
        PERMANENT_SESSION_LIFETIME=60*60*8,
    )

    channel=grpc.insecure_channel(os.getenv('GRPC_TARGET','localhost:50051')) if not stub_override else None
    stub=stub_override or api.TicketsServiceStub(channel)

    def chamar_grpc(method,req):
        try:
            return getattr(stub,method)(req,timeout=8)
        except grpc.RpcError as error:
            status=ERROS_HTTP.get(error.code(),500)
            return jsonify({'error':error.details() if status<500 else 'Serviço temporariamente indisponível.'}),status

    def perfil_atual():
        """Consulta a função do usuário no gRPC, sem confiar em papéis antigos do cookie."""
        if 'user_id' not in session:
            return None
        resultado = chamar_grpc('Overview', pb.UserRequest(user_id=session['user_id']))
        if isinstance(resultado, tuple):
            return resultado
        role = resultado.user.role
        if role not in ('ALUNO', 'ADMIN'):
            return jsonify({'error': 'Perfil de acesso inválido.'}), 403
        if session.get('role') != role:
            session['role'] = role
        return role

    def exigir_autenticacao(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if 'user_id' not in session:
                return jsonify({'error': 'Entre na sua conta para continuar.'}), 401
            return fn(*args, **kwargs)
        return wrapped

    def exigir_admin(fn):
        @exigir_autenticacao
        @wraps(fn)
        def wrapped(*args, **kwargs):
            papel = perfil_atual()
            if isinstance(papel, tuple):
                return papel
            if papel != 'ADMIN':
                return jsonify({'error': 'Acesso exclusivo de administrador.'}), 403
            return fn(*args, **kwargs)
        return wrapped

    @app.before_request
    def proteger_csrf():
        if request.path.startswith('/api/') and request.method in ('POST','PUT','PATCH','DELETE'):
            if not secrets.compare_digest(str(session.get('csrf','')),request.headers.get('X-CSRF-Token','')) or not session.get('csrf'):
                return jsonify({'error':'Token CSRF ausente ou inválido.'}),403

    @app.after_request
    def cabecalhos_seguranca(response):
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['X-Frame-Options']='DENY'
        response.headers['Content-Security-Policy']="default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'"
        response.headers['Referrer-Policy']='same-origin'
        response.headers['Cache-Control']='private, no-store' if (request.path in ('/', '/meus-tickets') or request.path.endswith(('.html', '.js')) or request.path.startswith('/api/')) else 'public, max-age=600'
        return response

    @app.get('/api/health')
    def saude():
        return {'status':'ok','backend':'http-gateway'}

    @app.get('/api/csrf')
    def obter_csrf():
        if not session.get('csrf'):
            session['csrf']=secrets.token_urlsafe(32)
        return jsonify({'csrf':session['csrf']})

    @app.post('/api/register')
    def cadastrar_usuario():
        data=request.get_json(silent=True) or {}
        result=chamar_grpc('Register',pb.RegisterRequest(name=str(data.get('name','')),
            email=str(data.get('email','')),matricula=str(data.get('matricula','')),
            password=str(data.get('password',''))))
        if isinstance(result,tuple): return result
        return jsonify({'message':'Conta criada com R$ 30,00 de saldo inicial. Faça login para continuar.','name':result.user.name}),201

    @app.post('/api/login')
    def autenticar_usuario():
        data=request.get_json(silent=True) or {}
        result=chamar_grpc('Login',pb.LoginRequest(identifier=str(data.get('identifier','')),
                                           password=str(data.get('password',''))))
        if isinstance(result,tuple): return result
        session.clear()
        session.permanent=True
        session['user_id']=result.user.id
        if result.user.role not in ('ALUNO', 'ADMIN'):
            return jsonify({'error': 'Perfil de acesso inválido.'}), 403
        session['role']=result.user.role
        session['csrf']=secrets.token_urlsafe(32)
        return jsonify({'name':result.user.name,'role':result.user.role})

    @app.post('/api/logout')
    def sair_sessao():
        session.clear()
        return jsonify({'message':'Sessão encerrada.'})

    def dia_para_json(d):
        return dict(date=d.date,principal=d.principal,acompanhamento=d.acompanhamento,
                    salada=d.salada,sobremesa=d.sobremesa,suco=d.suco,lunch_time=d.lunch_time,
                    capacity=d.capacity,occupied=d.occupied,remaining=d.remaining,
                    enabled=d.enabled,available=d.available,reason=d.reason,published=d.published)

    @app.get('/api/overview')
    @exigir_autenticacao
    def consultar_resumo():
        result=chamar_grpc('Overview',pb.UserRequest(user_id=session['user_id']))
        if isinstance(result,tuple): return result
        return jsonify({'user':{'id':result.user.id,'name':result.user.name,'email':result.user.email,
                     'matricula':result.user.matricula,'role':result.user.role},
                     'balance_cents':result.balance_cents,
                     'active_tickets':result.active_tickets,'price_cents':result.price_cents})

    @app.get('/api/days')
    @exigir_autenticacao
    def obter_dias():
        result=chamar_grpc('ListDays',pb.UserRequest(user_id=session['user_id']))
        if isinstance(result,tuple): return result
        from datetime import timedelta
        from .database import agora_local
        hoje = agora_local().date()
        segunda = hoje - timedelta(days=hoje.weekday())
        return jsonify({'days':[dia_para_json(day) for day in result.days],
                        'menu_week_start':segunda.isoformat(),
                        'today':hoje.isoformat()})

    @app.get('/api/tickets')
    @exigir_autenticacao
    def tickets():
        result=chamar_grpc('MyTickets',pb.UserRequest(user_id=session['user_id']))
        if isinstance(result,tuple): return result
        return jsonify({'tickets':[{'id':t.id,'date':t.date,'status':t.status,
                      'price_cents':t.price_cents,'created_at':t.created_at,
                      'original_date':t.original_date,'rescheduled_count':t.rescheduled_count,
                      'cancel_reason':t.cancel_reason} for t in result.tickets]})

    @app.post('/api/tickets/buy')
    @exigir_autenticacao
    def comprar_ticket():
        data=request.get_json(silent=True) or {}
        result=chamar_grpc('Buy',pb.BuyRequest(user_id=session['user_id'],date=str(data.get('date',''))))
        if isinstance(result,tuple): return result
        return jsonify({'ticket':{'id':result.ticket.id,'date':result.ticket.date,'status':result.ticket.status},
                        'balance_cents':result.balance_cents}),201

    @app.post('/api/tickets/checkout')
    @exigir_autenticacao
    def finalizar_carrinho():
        """Checkout do carrinho: autenticação via sessão, validação final no gRPC."""
        data=request.get_json(silent=True) or {}
        dates=data.get('dates')
        if (not isinstance(dates,list) or not 1 <= len(dates) <= 5
                or any(not isinstance(d,str) for d in dates)):
            return jsonify({'error':'Selecione de 1 a 5 datas válidas.'}),400
        result=chamar_grpc('BuyCart',pb.BuyCartRequest(user_id=session['user_id'], dates=dates))
        if isinstance(result,tuple): return result
        return jsonify({'tickets':[{'id':t.id,'date':t.date,'status':t.status}
                    for t in result.tickets], 'balance_cents':result.balance_cents}),201

    @app.post('/api/tickets/<int:ticket_id>/cancel')
    @exigir_autenticacao
    def cancelar_ticket(ticket_id):
        if (request.get_json(silent=True) or {}).get('confirmed') is not True:
            return jsonify({'error':'É necessário confirmar o cancelamento.'}),400
        result=chamar_grpc('Cancel',pb.CancelRequest(user_id=session['user_id'],ticket_id=ticket_id))
        if isinstance(result,tuple): return result
        return jsonify({'balance_cents':result.balance_cents,'message':result.message})

    @app.get('/meus-tickets')
    def atalho_meus_tickets():
        """Links antigos abrem agora a janela da página inicial.

        O JavaScript detecta #meus-tickets e exibe a lista em um modal azul.
        O cancelamento continua disponível na rota HTML de confirmação.
        """
        if 'user_id' not in session:
            return redirect(url_for('servir_frontend',filename='index.html'))
        return redirect(url_for('servir_frontend',filename='tela_inicial.html')+'#meus-tickets', code=302)

    @app.get('/tickets/<int:ticket_id>')
    def detalhes_ticket(ticket_id):
        """Página de detalhes e cancelamento independente de JavaScript."""
        if 'user_id' not in session:
            return redirect(url_for('servir_frontend',filename='index.html'))
        resposta = chamar_grpc('MyTickets', pb.UserRequest(user_id=session['user_id']))
        if isinstance(resposta, tuple):
            return resposta
        ticket = next((t for t in resposta.tickets if t.id == ticket_id), None)
        if ticket is None:
            return 'Ticket não encontrado.', 404
        return render_template_string("""<!doctype html><html lang="pt-BR"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Detalhes do ticket | Venda de Tickets - IFNMG</title>
<style>body{font-family:system-ui,Arial,sans-serif;background:#f5f7fb;color:#1a2237;margin:0}header{background:#0b2445;color:white;text-align:center;padding:20px;font-size:21px;font-weight:700}main{background:#fff;border:1px solid #cfd8e2;border-radius:13px;max-width:550px;padding:25px;margin:9vh auto;width:calc(100% - 32px)}p{line-height:1.6}.actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:20px}.actions a{border:1px solid #68218a;border-radius:7px;padding:11px 14px;text-decoration:none;color:#541c72}.actions .primary{background:#67248a;color:white}</style>
</head><body><header>Venda de Tickets - IFNMG</header><main><h1>Ticket #{{t.id}}</h1>
<p><strong>Data válida para a refeição:</strong> {{t.date}}</p><p><strong>Status:</strong> {{t.status}}</p>
{% if t.rescheduled_count %}<p>Remarcado da data original {{t.original_date}} ({{t.rescheduled_count}} semana(s)).</p>{% endif %}
<p><strong>Valor pago:</strong> R$ {{ '%.2f'|format(t.price_cents/100)|replace('.', ',') }}</p>
<div class="actions">{% if t.status=='ATIVO' %}<a class="primary" href="{{url_for('confirmar_cancelamento',ticket_id=t.id)}}">Cancelar ticket</a>{% endif %}
<a href="{{url_for('servir_frontend',filename='tela_inicial.html')}}">Voltar</a></div></main></body></html>""",t=ticket)

    @app.route('/tickets/<int:ticket_id>/cancelar', methods=['GET','POST'])
    def confirmar_cancelamento(ticket_id):
        """Confirmação renderizada pelo servidor: funciona sem JavaScript.

        A operação real só acontece após POST com token CSRF e confirmação.
        O gRPC também valida usuário dono do ticket, prazo e estado.
        """
        if 'user_id' not in session:
            return redirect(url_for('servir_frontend',filename='index.html'))
        resultado = chamar_grpc('MyTickets', pb.UserRequest(user_id=session['user_id']))
        if isinstance(resultado, tuple):
            return resultado
        ticket = next((t for t in resultado.tickets if t.id == ticket_id), None)
        if ticket is None:
            return 'Ticket não encontrado ou não pertence à sua conta.', 404
        if request.method == 'POST':
            token = request.form.get('csrf', '')
            if not session.get('csrf') or not secrets.compare_digest(str(session['csrf']), token):
                return 'Sessão inválida. Reabra a página de confirmação.', 403
            if request.form.get('confirmacao') != 'sim':
                return 'É necessário confirmar o cancelamento.', 400
            resposta = chamar_grpc('Cancel', pb.CancelRequest(user_id=session['user_id'], ticket_id=ticket_id))
            if isinstance(resposta, tuple):
                return resposta
            return redirect(url_for('cancelamento_realizado'), code=303)
        return render_template_string("""<!doctype html><html lang="pt-BR"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Confirmar cancelamento | Venda de Tickets - IFNMG</title>
<style>body{font-family:system-ui,Arial,sans-serif;background:#f5f7fb;color:#1b2440;margin:0}
header{background:#0b2445;color:#fff;padding:20px;text-align:center;font-size:20px;font-weight:700}
main{width:min(480px,calc(100% - 32px));margin:9vh auto;background:white;padding:28px;border-radius:14px;border:1px solid #d3d8e0;box-shadow:0 5px 24px #15294419}
h1{font-size:24px;margin-top:0}p{line-height:1.6}form{display:flex;gap:12px;flex-wrap:wrap;margin-top:28px}button,a{border:1px solid #642082;border-radius:8px;padding:12px 16px;text-decoration:none;font:600 15px system-ui;cursor:pointer}button{background:#642082;color:white}a{color:#642082;background:white}</style>
</head><body><header>Venda de Tickets - IFNMG</header><main><h1>Cancelar ticket</h1>
<p>Tem certeza que deseja cancelar este ticket?</p><p>Data: <strong>{{ data }}</strong></p>
{% if ativo %}<form method="post"><input type="hidden" name="csrf" value="{{ csrf }}">
<input type="hidden" name="confirmacao" value="sim"><button type="submit">Confirmar cancelamento</button>
<a href="{{url_for('servir_frontend',filename='tela_inicial.html')}}">Voltar</a></form>{% else %}<p>Este ticket já está {{ status|lower }}.</p>
<a href="{{url_for('servir_frontend',filename='tela_inicial.html')}}">Voltar</a>{% endif %}</main></body></html>""",
         data=ticket.date, status=ticket.status, ativo=ticket.status=='ATIVO', csrf=session.get('csrf',''))

    @app.get('/tickets/cancelado')
    def cancelamento_realizado():
        if 'user_id' not in session:
            return redirect(url_for('servir_frontend',filename='index.html'))
        return render_template_string("""<!doctype html><html lang="pt-BR"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Ticket cancelado | Venda de Tickets - IFNMG</title>
<style>body{font-family:system-ui,Arial,sans-serif;margin:0;background:#f5f7fb;color:#17233c}header{background:#0b2445;color:white;padding:20px;text-align:center;font-size:21px;font-weight:700}main{width:min(480px,calc(100% - 32px));margin:10vh auto;padding:30px;background:white;border:1px solid #d5dce6;border-radius:14px;text-align:center}a{display:inline-block;margin-top:20px;padding:13px 18px;border-radius:8px;color:white;background:#632085;text-decoration:none;font-weight:700}</style>
</head><body><header>Venda de Tickets - IFNMG</header><main>
<h1>Ticket cancelado com sucesso!</h1><p>O saldo foi devolvido à sua carteira e a vaga foi liberada.</p>
<a href="{{url_for('servir_frontend',filename='tela_inicial.html')}}">Voltar à página inicial</a></main></body></html>""")

    @app.get('/api/admin/stats')
    @exigir_admin
    def obter_estatisticas():
        result=chamar_grpc('AdminStats',pb.UserRequest(user_id=session['user_id']))
        if isinstance(result,tuple): return result
        return jsonify({'users':result.users,'tickets_active':result.tickets_active,
            'tickets_used':result.tickets_used,'tickets_cancelled':result.tickets_cancelled})

    @app.get('/api/admin/days')
    @exigir_admin
    def consultar_calendario_admin():
        resposta = chamar_grpc('AdminDays',pb.UserRequest(user_id=session['user_id']))
        if isinstance(resposta,tuple): return resposta
        return jsonify({'days':[dia_para_json(d) for d in resposta.days]})

    @app.post('/api/admin/tickets/<int:ticket_id>/utilizar')
    @exigir_admin
    def marcar_ticket_utilizado(ticket_id):
        resposta = chamar_grpc('UseTicket',pb.UseTicketRequest(
            user_id=session['user_id'],ticket_id=ticket_id))
        if isinstance(resposta,tuple): return resposta
        return jsonify({'message':'Ticket marcado como utilizado.','id':resposta.id,'status':resposta.status})

    @app.put('/api/admin/days/<day>')
    @exigir_admin
    def editar_dia_admin(day):
        data=request.get_json(silent=True) or {}
        try: capacity=int(data.get('capacity',400))
        except (TypeError,ValueError): return jsonify({'error':'Capacidade inválida.'}),400
        req=pb.UpdateDayRequest(user_id=session['user_id'],date=day,
            principal=str(data.get('principal','')),acompanhamento=str(data.get('acompanhamento','')),
            salada=str(data.get('salada','')),sobremesa=str(data.get('sobremesa','')),
            lunch_time=str(data.get('lunch_time','12:00')),capacity=capacity,enabled=data.get('enabled') is True)
        result=chamar_grpc('UpdateDay',req)
        if isinstance(result,tuple): return result
        return jsonify({'day':dia_para_json(result)})

    @app.post('/api/payment/<method>')
    @exigir_autenticacao
    def pagamento_indisponivel(method):
        return jsonify({'error':f'Pagamento por {method} indisponível. Utilize o saldo da carteira.'}),501

    @app.get('/')
    def pagina_raiz():
        papel = perfil_atual()
        if papel is None:
            return redirect(url_for('servir_frontend', filename='index.html'))
        if isinstance(papel, tuple):
            # Contas removidas não devem permanecer autenticadas com cookies antigos.
            if papel[1] in (401, 404):
                session.clear()
                return redirect(url_for('servir_frontend', filename='index.html'))
            return papel
        destino = 'admin.html' if papel == 'ADMIN' else 'tela_inicial.html'
        return redirect(url_for('servir_frontend', filename=destino))

    @app.get('/<path:filename>')
    def servir_frontend(filename):
        if filename in ('tela_inicial.html', 'pagamento.html', 'admin.html'):
            papel = perfil_atual()
            if papel is None:
                return redirect(url_for('servir_frontend', filename='index.html'))
            if isinstance(papel, tuple):
                return papel
            if filename == 'admin.html' and papel != 'ADMIN':
                return redirect(url_for('servir_frontend', filename='tela_inicial.html'))
            if filename != 'admin.html' and papel == 'ADMIN':
                return redirect(url_for('servir_frontend', filename='admin.html'))
        elif filename != 'index.html' and not filename.startswith(('css/', 'js/', 'images/')):
            return 'Recurso não encontrado', 404
        return send_from_directory(DIRETORIO_FRONTEND, filename)

    return app


app=create_app()
