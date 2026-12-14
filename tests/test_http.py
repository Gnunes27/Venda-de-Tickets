"""Testes de Flask+gRPC ponta a ponta. Rodam no Docker, que instala Flask."""
import os
os.environ.setdefault('FLASK_SECRET_KEY','CHAVE_SO_PARA_TESTES_NAO_UTILIZAR_EM_PRODUCAO')
import pytest
flask=pytest.importorskip('flask')
import grpc
from concurrent import futures
from datetime import datetime, timedelta, time
from backend import domain
from backend import database
from backend.grpc_server import TicketService
from backend.contracts import tickets_pb2_grpc
from backend.http_gateway import create_app


@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(database,'CAMINHO_BANCO',str(tmp_path/'web.sqlite3'))
    today=database.agora_local().date()
    monday=today+timedelta(days=(7-today.weekday())%7)
    morning=datetime.combine(monday,time(8,0),tzinfo=database.FUSO)
    monkeypatch.setattr(database,'agora_local',lambda:morning)
    monkeypatch.setattr(domain,'agora_local',lambda:morning)
    database.inicializar_banco()
    server=grpc.server(futures.ThreadPoolExecutor(max_workers=5))
    tickets_pb2_grpc.add_TicketsServiceServicer_to_server(TicketService(),server)
    port=server.add_insecure_port('127.0.0.1:0')
    server.start()
    channel=grpc.insecure_channel(f'127.0.0.1:{port}')
    app=create_app(stub_override=tickets_pb2_grpc.TicketsServiceStub(channel),secret_key='chave-teste-32-caracteres-internos')
    app.config['TESTING']=True
    try:
        with app.test_client() as c:
            yield c
    finally:
        channel.close()
        server.stop(grace=1).wait()


def csrf(c):
    return {'X-CSRF-Token':c.get('/api/csrf').json['csrf']}


def test_auth_csrf_saldo_inicial_e_fluxo_completo(client):
    assert client.get('/api/tickets').status_code==401
    assert client.post('/api/register',json={'name':'Teste'}).status_code==403  # sem CSRF
    result=client.post('/api/register',headers=csrf(client),json={
        'name':'Aluno de Exemplo','email':'aluno@teste.local',
        'matricula':'TEST1000','password':'senha123456'})
    assert result.status_code==201
    assert 'bonus_cents' not in result.json
    # A operação de recarga deve deixar de existir para todos os usuários.
    assert client.post('/api/wallet/topup',headers=csrf(client),json={'amount_cents':1000}).status_code in (404,405)
    assert client.post('/api/aid/claim',headers=csrf(client)).status_code in (404,405)
    result=client.post('/api/login',headers=csrf(client),json={'identifier':'TEST1000','password':'senha123456'})
    assert result.status_code==200
    account=client.get('/api/overview').json
    assert account['balance_cents']==3000 and 'aid' not in account
    assert client.get('/api/admin/stats').status_code==403
    assert client.post('/api/wallet/topup',headers=csrf(client),json={'amount_cents':3000}).status_code in (404,405)
    date=next(day['date'] for day in client.get('/api/dias').json['dias'] if day['available'])
    paid=client.post('/api/tickets/buy',json={'date':date},headers=csrf(client))
    assert paid.status_code==201
    assert paid.json['balance_cents']==2500
    duplicate=client.post('/api/tickets/buy',json={'date':date},headers=csrf(client))
    assert duplicate.status_code==409
    ticket_id=paid.json['ticket']['id']
    returned=client.post(f'/api/tickets/{ticket_id}/cancel',headers=csrf(client),json={'confirmed':True})
    assert returned.json['balance_cents']==3000
    assert client.post('/api/logout',headers=csrf(client)).status_code==200
    assert client.get('/api/overview').status_code==401


def test_checkout_lote_de_tickets(client):
    assert client.post('/api/register',headers=csrf(client),json={
        'name':'Aluno do Carrinho','email':'carrinho@exemplo.local',
        'matricula':'CARRINHO22','password':'senha123456'}).status_code==201
    assert client.post('/api/login',headers=csrf(client),json={
        'identifier':'CARRINHO22','password':'senha123456'}).status_code==200
    days=[d['date'] for d in client.get('/api/dias').json['dias'] if d['available']][:3]
    result=client.post('/api/tickets/checkout',headers=csrf(client),json={'dates':days})
    assert result.status_code==201
    assert len(result.json['tickets'])==3
    assert result.json['balance_cents']==1500
    assert client.post('/api/tickets/checkout',headers=csrf(client),json={'dates':days}).status_code==409
    assert len(client.get('/api/tickets').json['tickets'])==3


def test_cancelamento_exige_confirmacao_e_funciona_sem_js(client):
    from html import unescape
    import re
    headers=csrf(client)
    assert client.post('/api/register',headers=headers,json={
        'name':'Pessoa de Teste', 'email':'confirmacao@exemplo.test',
        'matricula':'CONFIRMA01','password':'senha123456'}).status_code==201
    assert client.post('/api/login',headers=headers,json={
        'identifier':'CONFIRMA01','password':'senha123456'}).status_code==200
    dia=next(d['date'] for d in client.get('/api/dias').json['dias'] if d['available'])
    ticket=client.post('/api/tickets/buy',headers=csrf(client),json={'date':dia}).json['ticket']['id']
    # JSON sem confirmação não pode cancelar nem liberar a vaga.
    assert client.post(f'/api/tickets/{ticket}/cancel',headers=csrf(client),json={}).status_code==400
    tela=client.get(f'/tickets/{ticket}/cancelar')
    assert tela.status_code==200
    assert 'Tem certeza que deseja cancelar este ticket?' in tela.get_data(as_text=True)
    assert client.get('/meus-tickets').headers['Location'].endswith('/tela_inicial.html#meus-tickets')
    assert client.post(f'/tickets/{ticket}/cancelar',data={'confirmacao':'sim','csrf':'incorreto'}).status_code==403
    token=re.search(r'name="csrf" value="([^"]+)"',tela.get_data(as_text=True)).group(1)
    resultado=client.post(f'/tickets/{ticket}/cancelar',data={'confirmacao':'sim','csrf':unescape(token)})
    assert resultado.status_code==303
    assert '/tickets/cancelado' in resultado.headers['Location']
    assert 'Ticket cancelado com sucesso' in client.get('/tickets/cancelado').get_data(as_text=True)
    assert client.get('/api/tickets').json['tickets'][0]['status']=='CANCELADO'


def test_cadastro_novo_sem_matricula_e_datas_semana(client):
    criado = client.post('/api/register', headers=csrf(client), json={
        'name':'Aluno Novo', 'email':'novo@exemplo.local', 'password':'senha123456'
    })
    assert criado.status_code == 201
    assert client.post('/api/login', headers=csrf(client), json={
        'identifier':'novo@exemplo.local', 'password':'senha123456'
    }).status_code == 200
    perfil = client.get('/api/overview').json
    assert perfil['user']['matricula'].startswith('WEB-')
    calendario = client.get('/api/dias').json
    assert len(calendario['menu_week_start']) == 10
    assert len(calendario['today']) == 10
    assert client.get('/tela_inicial.html').status_code == 200
    assert client.get('/inicio.html').status_code == 404


def test_prefixo_refeitorio_redirecionamentos(client):
    """ProxyFix deve gerar URLs com /refeitorio ao passar pelo Nginx."""
    cabecalhos = {'X-Forwarded-Prefix':'/refeitorio',
                  'X-Forwarded-Proto':'https',
                  'X-Forwarded-Host':'gnunes.abrdns.com'}
    resposta = client.get('/meus-tickets', headers=cabecalhos)
    assert resposta.status_code in (301, 302)
    assert resposta.headers['Location'].endswith('/refeitorio/index.html')


def test_aluno_nunca_recebe_painel_admin_mesmo_com_sessao_antiga(client):
    # Cadastro comum deve manter o papel ALUNO em todas as camadas.
    criado = client.post('/api/register', headers=csrf(client), json={
        'name': 'Aluno Sem Permissao', 'email': 'aluno.seguro@exemplo.local',
        'password': 'senha-de-teste-segura'
    })
    assert criado.status_code == 201
    login = client.post('/api/login', headers=csrf(client), json={
        'identifier': 'aluno.seguro@exemplo.local', 'password': 'senha-de-teste-segura'
    })
    assert login.status_code == 200
    assert login.json['role'] == 'ALUNO'
    assert client.get('/api/overview').json['user']['role'] == 'ALUNO'
    assert client.get('/').headers['Location'].endswith('/tela_inicial.html')
    assert client.get('/admin.html').headers['Location'].endswith('/tela_inicial.html')
    assert client.get('/api/admin/stats').status_code == 403
    assert client.get('/api/admin/dias').status_code == 403
    assert client.put('/api/admin/dias/2026-12-14', headers=csrf(client),
                      json={}).status_code == 403

    # Simula cookie antigo contendo papel ADMIN; o banco continua sendo a autoridade.
    with client.session_transaction() as sess:
        sess['role'] = 'ADMIN'
    assert client.get('/admin.html').headers['Location'].endswith('/tela_inicial.html')
    assert client.get('/api/admin/stats').status_code == 403
    assert client.get('/').headers['Location'].endswith('/tela_inicial.html')
    with client.session_transaction() as sess:
        assert sess['role'] == 'ALUNO'


def test_administrador_valido_e_rebaixamento_imediato(client):
    from backend.domain import gerar_hash_senha
    with database.transacao() as db:
        cur = db.execute("INSERT INTO usuarios(nome,email,matricula,senha_hash,perfil) VALUES(?,?,?,?, 'ADMIN')",
                         ('Administradora', 'admin.seguro@exemplo.local', 'ADM-SEGURO-01',
                          gerar_hash_senha('senha-de-teste-segura')))
        admin_id = cur.lastrowid
        db.execute('INSERT INTO carteiras(usuario_id,saldo_centavos) VALUES(?,0)', (admin_id,))
    login = client.post('/api/login', headers=csrf(client), json={
        'identifier': 'admin.seguro@exemplo.local', 'password': 'senha-de-teste-segura'
    })
    assert login.status_code == 200 and login.json['role'] == 'ADMIN'
    assert client.get('/').headers['Location'].endswith('/admin.html')
    assert client.get('/admin.html').status_code == 200
    assert client.get('/api/admin/stats').status_code == 200

    # Se o perfil for alterado no banco, a sessão antiga não preserva o acesso.
    with database.transacao() as db:
        db.execute("UPDATE usuarios SET perfil='ALUNO' WHERE id=?", (admin_id,))
    assert client.get('/admin.html').headers['Location'].endswith('/tela_inicial.html')
    assert client.get('/api/admin/stats').status_code == 403
    assert client.get('/').headers['Location'].endswith('/tela_inicial.html')


def test_root_e_rotas_respeitam_prefixo_do_nginx(client):
    forwarded = {'X-Forwarded-Prefix': '/refeitorio',
                 'X-Forwarded-Proto': 'https',
                 'X-Forwarded-Host': 'gnunes.abrdns.com'}
    assert client.get('/', headers=forwarded).headers['Location'].endswith('/refeitorio/index.html')
    assert client.post('/api/register', headers={**csrf(client), **forwarded}, json={
        'name': 'Aluno Prefixo', 'email': 'prefixo@exemplo.local', 'password': 'senha-de-teste-segura'
    }).status_code == 201
    assert client.post('/api/login', headers={**csrf(client), **forwarded}, json={
        'identifier': 'prefixo@exemplo.local', 'password': 'senha-de-teste-segura'
    }).status_code == 200
    assert client.get('/', headers=forwarded).headers['Location'].endswith('/refeitorio/tela_inicial.html')
    assert client.get('/admin.html', headers=forwarded).headers['Location'].endswith('/refeitorio/tela_inicial.html')
