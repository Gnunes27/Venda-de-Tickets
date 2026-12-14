"""Testes das regras mais importantes; cada teste usa um SQLite temporário."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone, time
from zoneinfo import ZoneInfo
import pytest

from backend import database, domain


@pytest.fixture(autouse=True)
def isolated_database(tmp_path,monkeypatch):
    monkeypatch.setattr(database,'CAMINHO_BANCO',str(tmp_path/'test.sqlite3'))
    # Fixamos o horário em uma segunda-feira às 8h para evitar testes
    # dependentes do dia/horário real (sábado, feriado, após o almoço).
    today=database.agora_local().date()
    monday=today+timedelta(days=(7-today.weekday())%7)
    morning=datetime.combine(monday,time(8,0),tzinfo=database.FUSO)
    monkeypatch.setattr(database,'agora_local',lambda:morning)
    monkeypatch.setattr(domain,'agora_local',lambda:morning)
    database.inicializar_banco()
    # Conta isolada somente no banco temporário usado pelos testes.
    with database.transacao() as db:
        cur=db.execute("INSERT INTO usuarios(nome,email,matricula,senha_hash,perfil) VALUES(?,?,?,?,?)",
                       ('Administrador', 'admin@teste.local', 'ADMINTEST', 'hash', 'ADMIN'))
        db.execute('INSERT INTO carteiras(usuario_id,saldo_centavos) VALUES(?,0)', (cur.lastrowid,))


def next_day():
    return domain.dias_da_semana()[0].isoformat()


def student(i):
    domain.cadastrar_usuario(f'Aluno Teste {i}',f'aluno{i}@exemplo.local',f'MAT{i:06d}','senha123456')
    u=domain.autenticar_usuario(f'aluno{i}@exemplo.local','senha123456')
    return u['id']


def money_student(i):
    """Cada novo aluno recebe exatamente R$ 30,00 na criação da conta."""
    uid=student(i)
    assert domain.consultar_resumo(uid)['balance_cents']==3000
    return uid


def test_saldo_inicial_creditado_uma_vez_e_registrado():
    uid=student(1)
    assert domain.consultar_resumo(uid)['balance_cents']==3000
    with database.connect() as db:
        extrato=db.execute("SELECT tipo,valor_centavos FROM movimentacoes_carteira WHERE usuario_id=?",(uid,)).fetchall()
    assert [(x['tipo'],x['valor_centavos']) for x in extrato]==[('SALDO_INICIAL',3000)]
    database.inicializar_banco()
    assert domain.consultar_resumo(uid)['balance_cents']==3000


def test_saldo_nao_volta_apos_gastar_e_reiniciar():
    uid=student(2)
    domain.comprar_ticket(uid,next_day())
    assert domain.consultar_resumo(uid)['balance_cents']==2500
    database.inicializar_banco()
    assert domain.consultar_resumo(uid)['balance_cents']==2500


def test_sem_recarga_por_codigo_ou_rpc():
    assert not hasattr(domain,'recarregar_saldo')
    with database.connect() as db:
        admin=db.execute("SELECT id FROM usuarios WHERE perfil='ADMIN'").fetchone()['id']
    assert domain.consultar_resumo(admin)['balance_cents']==0


def test_migracao_credita_somente_aluno_antigo_sem_movimentacoes():
    with database.transacao() as db:
        cur=db.execute("INSERT INTO usuarios(nome,email,matricula,senha_hash) VALUES(?,?,?,?)",
                       ('Aluno Antigo','antigo@exemplo.test','ANTIGO5','hash'))
        uid=cur.lastrowid
        db.execute('INSERT INTO carteiras(usuario_id,saldo_centavos) VALUES(?,0)',(uid,))
    database.inicializar_banco()
    assert domain.consultar_resumo(uid)['balance_cents']==3000
    database.inicializar_banco()
    assert domain.consultar_resumo(uid)['balance_cents']==3000

def test_cardapio_continua_sendo_gerado_semanas_depois_do_boot(monkeypatch):
    """Antes: 35 dias após subir o servidor, listar_dias() falhava com NOT_FOUND para todos."""
    uid=student(4)
    inicio=database.agora_local()
    for depois in (20,34,40,90):
        quando=inicio+timedelta(days=depois)
        monkeypatch.setattr(database,'agora_local',lambda q=quando:q)
        monkeypatch.setattr(domain,'agora_local',lambda q=quando:q)
        dias=domain.listar_dias(uid)
        assert len(dias)>0, f'sem dias {depois} dias após o boot'


def test_garantir_dias_nao_sobrescreve_cardapio_editado():
    admin=database.connect().execute("SELECT id FROM usuarios WHERE perfil='ADMIN'").fetchone()['id']
    dia=next_day()
    domain.atualizar_dia(admin,dia,'Feijoada','Arroz','Couve','Laranja','12:00',100,True)
    database.popular_dias()
    database.garantir_dias(margem_dias=3650)  # força nova geração
    with database.connect() as db:
        assert db.execute("SELECT principal FROM dias WHERE data=?",(dia,)).fetchone()[0]=='Feijoada'


def test_login_nao_bloqueia_escritas():
    """Antes o PBKDF2 rodava dentro de BEGIN IMMEDIATE: login esperava (e travava) todas as escritas."""
    import time
    student(5)
    with database.transacao() as db:          # outra pessoa está gravando agora
        db.execute("UPDATE carteiras SET saldo_centavos=saldo_centavos WHERE usuario_id=1")
        inicio=time.perf_counter()
        assert domain.autenticar_usuario('aluno5@exemplo.local','senha123456')['email']=='aluno5@exemplo.local'
        with pytest.raises(domain.ErroNegocio,match='inválidos'):
            domain.autenticar_usuario('aluno5@exemplo.local','senha-errada')
        assert time.perf_counter()-inicio<3, 'login ficou esperando o lock de escrita'


def test_compra_cancelamento_e_duplicidade():
    uid=money_student(2)
    day=next_day()
    ticket,balance=domain.comprar_ticket(uid,day)
    assert balance==2500
    assert ticket['status']=='ATIVO'
    with pytest.raises(domain.ErroNegocio,match='já possui'):
        domain.comprar_ticket(uid,day)
    assert domain.cancelar_ticket(uid,ticket['id'])==3000
    assert domain.consultar_resumo(uid)['active_tickets']==0
    with pytest.raises(domain.ErroNegocio,match='já foi cancelado'):
        domain.cancelar_ticket(uid,ticket['id'])
    replacement,balance2=domain.comprar_ticket(uid,day)
    assert replacement['id']!=ticket['id'] and balance2==2500


def test_sem_saldo_nao_compra():
    uid=student(3)
    # Zera a carteira para simular que o crédito inicial já foi utilizado.
    with database.transacao() as db:
        db.execute('UPDATE carteiras SET saldo_centavos=0 WHERE usuario_id=?',(uid,))
    with pytest.raises(domain.ErroNegocio,match='Saldo insuficiente'):
        domain.comprar_ticket(uid,next_day())
    assert domain.listar_meus_tickets(uid)==[]


def test_concorrencia_ultima_vaga():
    day=next_day()
    # Reduzimos a capacidade para UMA vaga e fazemos duas compras ao mesmo tempo.
    with database.transacao() as db:
        db.execute('UPDATE dias SET capacidade=1 WHERE data=?',(day,))
    students=[money_student(10),money_student(11)]
    def try_buy(uid):
        try:return ('ok',domain.comprar_ticket(uid,day))
        except domain.ErroNegocio as error:return ('rejected',error.message)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results=list(executor.map(try_buy,students))
    assert sorted(status for status,_ in results)==['ok','rejected']
    with database.connect() as db:
        count=db.execute("SELECT COUNT(*) FROM tickets WHERE data_refeicao=? AND situacao='ATIVO'",(day,)).fetchone()[0]
    assert count==1


def test_prazo_uma_hora_antes_da_refeicao(monkeypatch):
    uid=money_student(30)
    day=next_day()
    dt=datetime.fromisoformat(day+'T11:00:00').replace(tzinfo=ZoneInfo('America/Sao_Paulo'))
    monkeypatch.setattr(domain,'agora_local',lambda:dt)
    with pytest.raises(domain.ErroNegocio,match='Prazo de compra encerrado'):
        domain.comprar_ticket(uid,day)


def test_nao_existe_funcao_de_credito_livre():
    # Nenhuma função de recarga livre deve estar disponível no domínio.
    assert not hasattr(domain, 'recarregar_saldo')


def test_senha_incorreta():
    student(50)
    with pytest.raises(domain.ErroNegocio):domain.autenticar_usuario('aluno50@exemplo.local','errada123')


def test_capacidade_absoluta_400():
    # Simula 399 compras já confirmadas sem precisar criar 399 senhas.
    day=next_day()
    with database.transacao() as db:
        for i in range(399):
            cur=db.execute("INSERT INTO usuarios(nome,email,matricula,senha_hash,perfil) VALUES(?,?,?,?, 'ALUNO')",
                           (f'Teste {i}',f'teste{i}@local.test',f'SEED{i}', 'hash-de-exemplo'))
            db.execute("INSERT INTO tickets(usuario_id,data_refeicao,situacao,preco_centavos,criado_em) VALUES(?,?,'ATIVO',500,?)",
                       (cur.lastrowid,day,domain.formatar_utc()))
    ultimo=money_student(90)
    dominio,valor=domain.comprar_ticket(ultimo,day)
    assert dominio['id'] and valor==2500
    excedente=money_student(91)
    with pytest.raises(domain.ErroNegocio,match='Vagas esgotadas'):
        domain.comprar_ticket(excedente,day)
    with database.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM tickets WHERE data_refeicao=? AND situacao='ATIVO'",(day,)).fetchone()[0]==400


def test_carrinho_compra_quatro_dias_em_uma_vez():
    uid=money_student(101)
    dates=[d.isoformat() for d in domain.dias_da_semana()][:4]
    issued, remaining=domain.comprar_carrinho(uid,dates)
    assert len(issued)==4 and remaining==1000
    assert [t['date'] for t in issued]==dates
    assert domain.consultar_resumo(uid)['active_tickets']==4
    with database.connect() as db:
        count=db.execute("SELECT COUNT(*) FROM movimentacoes_carteira WHERE usuario_id=? AND tipo='COMPRA'", (uid,)).fetchone()[0]
        assert count==4


def test_carrinho_sem_saldo_nao_emite_nada():
    uid=money_student(102)
    dates=[d.isoformat() for d in domain.dias_da_semana()]
    # Diminui o saldo para R$ 10,00; cinco tickets custam R$ 25,00.
    with database.transacao() as db:
        db.execute('UPDATE carteiras SET saldo_centavos=1000 WHERE usuario_id=?', (uid,))
    with pytest.raises(domain.ErroNegocio, match='Saldo insuficiente'):
        domain.comprar_carrinho(uid,dates)
    assert domain.consultar_resumo(uid)['balance_cents']==1000
    assert domain.listar_meus_tickets(uid)==[]


def test_carrinho_data_ja_comprada_cancela_todo_pedido():
    uid=money_student(103)
    dates=[d.isoformat() for d in domain.dias_da_semana()][:3]
    first,_=domain.comprar_ticket(uid,dates[1])
    with pytest.raises(domain.ErroNegocio, match='já possui'):
        domain.comprar_carrinho(uid,dates)
    current=domain.listar_meus_tickets(uid)
    assert len(current)==1 and current[0]['id']==first['id']
    assert domain.consultar_resumo(uid)['balance_cents']==2500


def test_carrinho_com_dia_esgotado_nao_compra_dias_restantes():
    uid=money_student(104)
    dates=[d.isoformat() for d in domain.dias_da_semana()][:2]
    with database.transacao() as db:
        db.execute('UPDATE dias SET capacidade=0 WHERE data=?',(dates[1],))
    with pytest.raises(domain.ErroNegocio, match='Vagas esgotadas'):
        domain.comprar_carrinho(uid,dates)
    assert domain.listar_meus_tickets(uid)==[]
    assert domain.consultar_resumo(uid)['balance_cents']==3000


def test_carrinho_rejeita_datas_duplicadas():
    uid=money_student(105)
    day=next_day()
    with pytest.raises(domain.ErroNegocio, match='datas repetidas'):
        domain.comprar_carrinho(uid,[day,day])
    assert domain.listar_meus_tickets(uid)==[]


def test_carrinhos_concorrentes_sem_venda_parcial():
    dates=[d.isoformat() for d in domain.dias_da_semana()][:2]
    with database.transacao() as db:
        for d in dates:
            db.execute('UPDATE dias SET capacidade=1 WHERE data=?',(d,))
    users=[money_student(110),money_student(111)]
    def attempt(uid):
        try:return ('ok',domain.comprar_carrinho(uid,dates))
        except domain.ErroNegocio:return ('rejected',None)
    with ThreadPoolExecutor(max_workers=2) as executor:
        result=list(executor.map(attempt, users))
    assert sorted(state for state,_ in result)==['ok','rejected']
    active_counts=[len([t for t in domain.listar_meus_tickets(uid) if t['status']=='ATIVO']) for uid in users]
    assert sorted(active_counts)==[0,2]


def test_saldo_inicial_paga_cinco_dias():
    uid=money_student(119)
    dates=[d.isoformat() for d in domain.dias_da_semana()][:5]
    issued, remaining=domain.comprar_carrinho(uid, dates)
    assert len(issued)==5
    assert remaining==500  # R$ 30 - cinco tickets de R$ 5 = R$ 5.


def test_nao_cria_contas_automaticas():
    # O administrador foi criado pela fixture apenas no banco de testes.
    with database.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1
    database.inicializar_banco()
    with database.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0] == 1


# ---------------------- NOVAS REGRAS DE VALIDADE -----------------------

def test_cardapio_automatico_e_admin_pode_substituir():
    aluno = money_student(210)
    with database.connect() as db:
        admin = db.execute("SELECT id FROM usuarios WHERE perfil='ADMIN'").fetchone()['id']
    dias = domain.listar_dias(aluno)
    assert len(dias) >= 10
    amanha = dias[1]
    assert amanha['published'] is True
    assert amanha['principal'] != database.CARDAPIO_NAO_DIVULGADO
    assert len({d['principal'] for d in dias[:5]}) >= 2
    futuras = domain.listar_dias_admin(admin)
    assert len(futuras) >= 40
    data = amanha['date']
    atualizado = domain.atualizar_dia(admin, data, 'Macarronada', 'Feijão', 'Salada',
                                       'Maçã', '12:00', 400, True)
    assert atualizado['published'] is True
    assert next(d for d in domain.listar_dias(aluno) if d['date']==data)['principal']=='Macarronada'
    database.inicializar_banco()
    assert next(d for d in domain.listar_dias(aluno) if d['date']==data)['principal']=='Macarronada'


def test_ticket_nao_utilizado_passa_para_mesmo_dia_sem_cobrar_novamente(monkeypatch):
    aluno = money_student(211)
    hoje = domain.agora_local()
    segunda = hoje.date().isoformat()
    ticket, saldo = domain.comprar_ticket(aluno, segunda)
    assert saldo == 2500
    proxima = hoje + timedelta(days=1)
    monkeypatch.setattr(database, 'agora_local', lambda: proxima)
    monkeypatch.setattr(domain, 'agora_local', lambda: proxima)
    atual = domain.listar_meus_tickets(aluno)[0]
    assert atual['id'] == ticket['id']
    assert atual['date'] == (hoje.date() + timedelta(days=7)).isoformat()
    assert atual['original_date'] == segunda
    assert atual['rescheduled_count'] == 1
    assert domain.consultar_resumo(aluno)['balance_cents'] == 2500
    assert domain.regularizar_tickets_nao_utilizados() == 0
    with database.connect() as db:
        extrato = db.execute("SELECT tipo FROM movimentacoes_carteira WHERE usuario_id=?",
                             (aluno,)).fetchall()
        assert [r['tipo'] for r in extrato] == ['SALDO_INICIAL','COMPRA']


def test_ticket_utilizado_nao_e_transferido(monkeypatch):
    aluno = money_student(212)
    with database.connect() as db:
        admin = db.execute("SELECT id FROM usuarios WHERE perfil='ADMIN'").fetchone()['id']
    agora = domain.agora_local()
    data = agora.date().isoformat()
    ticket,_ = domain.comprar_ticket(aluno,data)
    horario_almoco=agora.replace(hour=12,minute=15)
    monkeypatch.setattr(domain,'agora_local',lambda:horario_almoco)
    usado = domain.utilizar_ticket(admin,ticket['id'])
    assert usado['status']=='UTILIZADO'
    depois = agora + timedelta(days=1)
    monkeypatch.setattr(database,'agora_local',lambda:depois)
    monkeypatch.setattr(domain,'agora_local',lambda:depois)
    assert domain.listar_meus_tickets(aluno)[0]['status']=='UTILIZADO'
    assert domain.listar_meus_tickets(aluno)[0]['date']==data
    with pytest.raises(domain.ErroNegocio,match='não está ativo'):
        domain.utilizar_ticket(admin,ticket['id'])


def test_sem_vagas_na_semana_seguinte_estorna_automaticamente(monkeypatch):
    aluno = money_student(213)
    agora = domain.agora_local()
    atual = agora.date().isoformat()
    destino = (agora.date()+timedelta(days=7)).isoformat()
    ticket,_ = domain.comprar_ticket(aluno,atual)
    with database.transacao() as db:
        db.execute('UPDATE dias SET capacidade=0 WHERE data=?',(destino,))
    depois=agora+timedelta(days=1)
    monkeypatch.setattr(database,'agora_local',lambda:depois)
    monkeypatch.setattr(domain,'agora_local',lambda:depois)
    item=domain.listar_meus_tickets(aluno)[0]
    assert item['status']=='CANCELADO'
    assert item['cancel_reason']=='REMARCACAO_IMPOSSIVEL'
    assert domain.consultar_resumo(aluno)['balance_cents']==3000
    assert domain.consultar_resumo(aluno)['balance_cents']==3000
    with database.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM movimentacoes_carteira WHERE ticket_id=? AND tipo='ESTORNO_REMARCACAO'",
                          (ticket['id'],)).fetchone()[0]==1


def test_semana_seguinte_ja_comprada_nao_duplica_ticket(monkeypatch):
    aluno = money_student(214)
    agora = domain.agora_local()
    primeiro = agora.date().isoformat()
    segundo = (agora.date()+timedelta(days=7)).isoformat()
    antigo,_=domain.comprar_ticket(aluno,primeiro)
    # Esta data está entre as dez opções exibidas ao aluno.
    futuro,_=domain.comprar_ticket(aluno,segundo)
    after=agora+timedelta(days=1)
    monkeypatch.setattr(database,'agora_local',lambda:after)
    monkeypatch.setattr(domain,'agora_local',lambda:after)
    tickets=domain.listar_meus_tickets(aluno)
    assert len(tickets)==2
    assert next(t for t in tickets if t['id']==antigo['id'])['status']=='CANCELADO'
    assert next(t for t in tickets if t['id']==futuro['id'])['status']=='ATIVO'
    assert domain.consultar_resumo(aluno)['balance_cents']==2500


def test_tickets_transfere_novamente_na_semana_seguinte_se_ainda_nao_usado(monkeypatch):
    aluno=money_student(215)
    agora=domain.agora_local()
    ticket,_=domain.comprar_ticket(aluno,agora.date().isoformat())
    depois=agora+timedelta(days=8)
    monkeypatch.setattr(database,'agora_local',lambda:depois)
    monkeypatch.setattr(domain,'agora_local',lambda:depois)
    result=domain.listar_meus_tickets(aluno)[0]
    assert result['id']==ticket['id']
    assert result['date']==(agora.date()+timedelta(days=14)).isoformat()
    assert result['rescheduled_count']==2
    assert domain.consultar_resumo(aluno)['balance_cents']==2500


def test_validacao_so_dentro_do_horario_da_refeicao(monkeypatch):
    aluno=money_student(216)
    with database.connect() as db:
        admin=db.execute("SELECT id FROM usuarios WHERE perfil='ADMIN'").fetchone()['id']
    agora=domain.agora_local()
    ticket,_=domain.comprar_ticket(aluno,agora.date().isoformat())
    with pytest.raises(domain.ErroNegocio, match='Fora do horário'):
        domain.utilizar_ticket(admin,ticket['id'])
    depois=agora.replace(hour=11,minute=30)
    monkeypatch.setattr(domain,'agora_local',lambda:depois)
    assert domain.utilizar_ticket(admin,ticket['id'])['status']=='UTILIZADO'


def test_migracao_de_schema_mais_antigo_preserva_usuarios_e_tickets():
    aluno=money_student(217)
    dia=next_day()
    ticket,_=domain.comprar_ticket(aluno,dia)
    # Simula as colunas que não existiam nos ZIPs anteriores.
    with database.connect() as db:
        db.execute('ALTER TABLE dias DROP COLUMN publicado')
        for nome in ('data_original','quantidade_remarcacoes','motivo_cancelamento','utilizado_em'):
            db.execute(f'ALTER TABLE tickets DROP COLUMN {nome}')
    database.inicializar_banco()
    with database.connect() as db:
        conta=db.execute('SELECT id FROM usuarios WHERE id=?',(aluno,)).fetchone()
        cupom=db.execute('SELECT data_original,quantidade_remarcacoes FROM tickets WHERE id=?',(ticket['id'],)).fetchone()
        assert conta is not None
        assert cupom['data_original']==dia
        assert cupom['quantidade_remarcacoes']==0
        assert db.execute('SELECT COUNT(*) FROM dias WHERE publicado=0').fetchone()[0]==0


def test_cadastro_sem_matricula_cria_identificador_interno():
    """O aluno não informa matrícula na nova tela de cadastro."""
    primeiro = domain.cadastrar_usuario('Aluno Sem Matricula', 'sem-matricula@exemplo.local', '', 'senha123456')
    segundo = domain.cadastrar_usuario('Outro Aluno', 'outro@exemplo.local', '', 'senha123456')
    assert primeiro['matricula'].startswith('WEB-')
    assert segundo['matricula'].startswith('WEB-')
    assert primeiro['matricula'] != segundo['matricula']
    assert domain.autenticar_usuario('sem-matricula@exemplo.local', 'senha123456')['id'] == primeiro['id']
    assert domain.consultar_resumo(primeiro['id'])['balance_cents'] == 3000


def test_listagem_inclui_cardapio_da_semana_corrente_e_compra_futura(monkeypatch):
    """Os dias anteriores da semana aparecem no cardápio, sem liberar compras retroativas."""
    uid = student(876)
    segunda = database.agora_local()
    quarta = segunda + timedelta(days=2)
    monkeypatch.setattr(database, 'agora_local', lambda: quarta)
    monkeypatch.setattr(domain, 'agora_local', lambda: quarta)
    dias = domain.listar_dias(uid)
    por_data = {d['date']: d for d in dias}
    for deslocamento in range(5):
        assert (segunda.date() + timedelta(days=deslocamento)).isoformat() in por_data
    assert por_data[segunda.date().isoformat()]['available'] is False
    assert any(d['available'] for d in dias if d['date'] > quarta.date().isoformat())


def test_cardapio_rotativo_fixo_para_a_mesma_data():
    from datetime import date
    dia=date(2026,12,14)
    assert database.cardapio_automatico(dia)==database.cardapio_automatico(dia)
    assert database.cardapio_automatico(dia)!=database.cardapio_automatico(dia+timedelta(days=1))


def test_migracao_cardapios_pendentes_sem_duplicar_dados():
    dia=next_day()
    with database.transacao() as db:
        db.execute("UPDATE dias SET principal=?, acompanhamento=?, salada=?, sobremesa=?, publicado=0 WHERE data=?",
            ('Ainda não divulgado',)*4+(dia,))
    database.inicializar_banco()
    with database.connect() as db:
        r=db.execute('SELECT principal,publicado FROM dias WHERE data=?',(dia,)).fetchone()
    assert r['publicado']==1
    assert r['principal']==database.cardapio_automatico(__import__('datetime').date.fromisoformat(dia))[0]


def test_descricao_cardapio_inclui_suco_consistente_com_data():
    from datetime import date
    aluno=student(995)
    dias=domain.listar_dias(aluno)
    assert dias
    for item in dias:
        assert item['suco'] == database.suco_do_dia(date.fromisoformat(item['date']))
        assert item['suco']
    assert database.suco_do_dia(date(2026,12,14)) == database.suco_do_dia(date(2026,12,14))
