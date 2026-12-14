"""Regras de negócio executadas pelo servidor gRPC."""
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from .database import connect, transacao, agora_local, garantir_dias, adicionar_datas, FUSO, PRECO_TICKET_CENTAVOS, CAPACIDADE_MAXIMA, SALDO_INICIAL_CENTAVOS, suco_do_dia

class ErroNegocio(Exception):
    def __init__(self, message, kind="INVALID_ARGUMENT"):
        self.message, self.kind = message, kind
        super().__init__(message)


def exigir(ok, message, kind="INVALID_ARGUMENT"):
    if not ok:
        raise ErroNegocio(message, kind)


def agora_utc():
    return datetime.now(timezone.utc)


def formatar_utc(dt=None):
    return (dt or agora_utc()).isoformat()


def gerar_hash_senha(password):
    """Hash com salt aleatório: nunca armazenar senha legível no banco."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"


def verificar_senha(password, stored):
    try:
        alg, rounds, salt, digest = stored.split("$")
        if alg != "pbkdf2_sha256": return False
        calculated = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(calculated, bytes.fromhex(digest))
    except (ValueError, TypeError):
        return False


def cadastrar_usuario(name, email, matricula, password):
    name, email, matricula = name.strip(), email.strip().lower(), matricula.strip()
    if not matricula:
        matricula = 'WEB-' + secrets.token_hex(10).upper()
    exigir(3 <= len(name) <= 90, "Nome deve ter entre 3 e 90 caracteres.")
    exigir(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email) and len(email) <= 120, "E-mail inválido.")
    exigir(re.fullmatch(r"[A-Za-z0-9._-]{4,30}", matricula), "Matrícula deve ter de 4 a 30 caracteres.")
    exigir(8 <= len(password) <= 128, "Senha deve ter de 8 a 128 caracteres.")
    try:
        with transacao() as db:
            cur = db.execute("INSERT INTO usuarios(nome,email,matricula,senha_hash,perfil) VALUES(?,?,?,?,'ALUNO')",
                             (name, email, matricula, gerar_hash_senha(password)))
            user_id = cur.lastrowid
            db.execute("INSERT INTO carteiras(usuario_id,saldo_centavos) VALUES(?,?)", (user_id, SALDO_INICIAL_CENTAVOS))
            db.execute("INSERT INTO movimentacoes_carteira(usuario_id,tipo,valor_centavos,criado_em) VALUES(?,?,?,?)",
                       (user_id, 'SALDO_INICIAL', SALDO_INICIAL_CENTAVOS, formatar_utc()))
    except sqlite3.IntegrityError:
        raise ErroNegocio("Já existe uma conta com este e-mail (ou identificador cadastrado).", "ALREADY_EXISTS")
    return buscar_usuario(user_id)


def buscar_usuario(user_id, db=None):
    own = db is None
    db = db or connect()
    try:
        row = db.execute("SELECT id,nome AS name,email,matricula,perfil AS role,primeiro_login_em AS first_login_at FROM usuarios WHERE id=?", (user_id,)).fetchone()
        exigir(row is not None, "Usuário não encontrado.", "NOT_FOUND")
        return dict(row)
    finally:
        if own: db.close()


def autenticar_usuario(identifier, password):
    exigir(identifier.strip() and password, "Informe matrícula/e-mail e senha.")
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM usuarios WHERE lower(email)=lower(?) OR matricula=?",
                         (identifier.strip(), identifier.strip())).fetchone()
    exigir(row is not None and verificar_senha(password, row['senha_hash']),
           "Usuário ou senha inválidos.", "UNAUTHENTICATED")
    return buscar_usuario(row['id'])


def exigir_aluno(db, user_id):
    user = buscar_usuario(user_id, db)
    exigir(user['role'] == 'ALUNO', "Operação reservada a alunos.", "PERMISSION_DENIED")
    return user


def exigir_administrador(db, user_id):
    user = buscar_usuario(user_id, db)
    exigir(user['role'] == 'ADMIN', "Acesso exclusivo de administrador.", "PERMISSION_DENIED")
    return user


def consultar_saldo(db, user_id):
    row = db.execute("SELECT saldo_centavos FROM carteiras WHERE usuario_id=?", (user_id,)).fetchone()
    exigir(row is not None, "Carteira não encontrada.", "NOT_FOUND")
    return row['saldo_centavos']




def regularizar_tickets_nao_utilizados():
    """Reagenda tickets ativos vencidos (+7 dias) ou estorna em caso de conflito.

    A transação protege saldo, disponibilidade e duplicidade.
    """
    garantir_dias()
    hoje = agora_local().date()
    alteracoes = 0
    with transacao() as db:
        antigos = db.execute(
            "SELECT * FROM tickets WHERE situacao='ATIVO' AND data_refeicao < ? ORDER BY data_refeicao,id",
            (hoje.isoformat(),)
        ).fetchall()
        for ticket in antigos:
            anterior = date.fromisoformat(ticket['data_refeicao'])
            destino = anterior + timedelta(days=7)
            semanas = 1
            while destino < hoje:
                destino += timedelta(days=7)
                semanas += 1
            adicionar_datas(db, [destino])
            destino_iso = destino.isoformat()
            dia = buscar_dia(db, destino_iso)
            outros = db.execute(
                "SELECT 1 FROM tickets WHERE usuario_id=? AND data_refeicao=? "
                "AND situacao IN ('ATIVO','UTILIZADO') AND id<>?",
                (ticket['usuario_id'], destino_iso, ticket['id'])
            ).fetchone()
            ocupacao = db.execute(
                "SELECT COUNT(*) FROM tickets WHERE data_refeicao=? AND situacao IN ('ATIVO','UTILIZADO')",
                (destino_iso,)
            ).fetchone()[0]
            if dia['ativo'] and not outros and ocupacao < dia['capacidade']:
                db.execute(
                    "UPDATE tickets SET data_refeicao=?, quantidade_remarcacoes=quantidade_remarcacoes+?, "
                    "data_original=COALESCE(data_original, data_refeicao) "
                    "WHERE id=? AND situacao='ATIVO'",
                    (destino_iso, semanas, ticket['id'])
                )
            else:
                db.execute(
                    "UPDATE tickets SET situacao='CANCELADO',cancelado_em=?, "
                    "motivo_cancelamento='REMARCACAO_IMPOSSIVEL' WHERE id=?",
                    (formatar_utc(), ticket['id'])
                )
                db.execute(
                    "UPDATE carteiras SET saldo_centavos=saldo_centavos+? WHERE usuario_id=?",
                    (ticket['preco_centavos'], ticket['usuario_id'])
                )
                db.execute(
                    "INSERT INTO movimentacoes_carteira(usuario_id,tipo,valor_centavos,ticket_id,criado_em) "
                    "VALUES(?,'ESTORNO_REMARCACAO',?,?,?)",
                    (ticket['usuario_id'],ticket['preco_centavos'],ticket['id'],formatar_utc())
                )
            alteracoes += 1
    return alteracoes


def utilizar_ticket(admin_id, ticket_id):
    """O funcionário ADMIN marca o ticket como consumido e impede a remarcação.

    Na versão atual é uma validação pelo número do ticket (sem QR Code).
    Só funciona na data da refeição. O valor e a data não vêm do navegador.
    """
    regularizar_tickets_nao_utilizados()
    with transacao() as db:
        exigir_administrador(db,admin_id)
        ticket = db.execute('SELECT * FROM tickets WHERE id=?',(ticket_id,)).fetchone()
        exigir(ticket is not None,'Ticket não encontrado.','NOT_FOUND')
        exigir(ticket['situacao']=='ATIVO','Este ticket não está ativo.','FAILED_PRECONDITION')
        agora = agora_local()
        exigir(ticket['data_refeicao']==agora.date().isoformat(),
               'O ticket só pode ser utilizado na data indicada.','FAILED_PRECONDITION')
        dia = buscar_dia(db, ticket['data_refeicao'])
        inicio = limite_compra(agora.date(), dia['horario_almoco'])
        fim = inicio + timedelta(hours=3)
        exigir(inicio <= agora < fim,
               'Fora do horário de validação da refeição.','FAILED_PRECONDITION')
        db.execute("UPDATE tickets SET situacao='UTILIZADO',utilizado_em=? WHERE id=?",
                   (formatar_utc(), ticket_id))
        return dict(id=ticket['id'],date=ticket['data_refeicao'],status='UTILIZADO',
                    price_cents=ticket['preco_centavos'],created_at=ticket['criado_em'],
                    original_date=ticket['data_original'] or ticket['data_refeicao'],
                    rescheduled_count=ticket['quantidade_remarcacoes'],cancel_reason='')

def consultar_resumo(user_id):
    regularizar_tickets_nao_utilizados()
    with closing(connect()) as db:
        user = buscar_usuario(user_id, db)
        amount = consultar_saldo(db, user_id)
        active = db.execute("SELECT COUNT(*) FROM tickets WHERE usuario_id=? AND situacao='ATIVO'", (user_id,)).fetchone()[0]
        return dict(user=user, balance_cents=amount, active_tickets=active, price_cents=PRECO_TICKET_CENTAVOS)


def dias_exibicao(today=None):
    """Devolve os próximos dez dias úteis, inclusive amanhã e a semana seguinte.

    A listagem de cardápios pode mostrar datas que ainda não foram publicadas.
    Disponibilidade de compra continua sujeita ao prazo e aos demais controles.
    """
    today = today or agora_local().date()
    dias = []
    deslocamento = 0
    while len(dias) < 10:
        d = today + timedelta(days=deslocamento)
        if d.weekday() < 5:
            dias.append(d)
        deslocamento += 1
    return dias


def dias_da_semana(today=None, now=None):
    """Dias restantes da semana; se acabou, mostra a semana seguinte.

    Decisão de escopo: em finais de semana, a compra antecipada é para a próxima semana.
    """
    now = now or agora_local()
    today = today or now.date()
    monday = today - timedelta(days=today.weekday())
    options = [monday + timedelta(days=i) for i in range(5)]
    future = [day for day in options if day >= today]
    if not future:
        monday += timedelta(days=7)
        future = [monday + timedelta(days=i) for i in range(5)]
    return future


def limite_compra(day, lunch_time):
    hour, minute = map(int, lunch_time.split(':'))
    return datetime(day.year,day.month,day.day,hour,minute,tzinfo=FUSO) - timedelta(hours=1)


def buscar_dia(db, date_string):
    row = db.execute("SELECT * FROM dias WHERE data=?", (date_string,)).fetchone()
    exigir(row is not None, "Esta data não está cadastrada para almoço.", "NOT_FOUND")
    return row


def montar_dia(db, row, now=None):
    now = now or agora_local()
    day = date.fromisoformat(row['data'])
    occupied = db.execute("SELECT COUNT(*) FROM tickets WHERE data_refeicao=? AND situacao IN ('ATIVO','UTILIZADO')", (row['data'],)).fetchone()[0]
    remaining = max(0, row['capacidade'] - occupied)
    allowed = day in dias_exibicao(now.date())
    if not row['ativo']: reason = 'Refeitório fechado nesta data.'
    elif not allowed: reason = 'Data fora do período de compra.'
    elif now >= limite_compra(day, row['horario_almoco']): reason = 'Prazo de compra encerrado (1 hora antes do almoço).'
    elif remaining <= 0: reason = 'Vagas esgotadas.'
    else: reason = ''
    return dict(date=row['data'],principal=row['principal'],acompanhamento=row['acompanhamento'],
                salada=row['salada'],sobremesa=row['sobremesa'],
                suco=suco_do_dia(day),lunch_time=row['horario_almoco'],
                capacity=row['capacidade'],occupied=occupied,remaining=remaining,enabled=bool(row['ativo']),
                available=not bool(reason),reason=reason,published=bool(row['publicado']))


def listar_dias(user_id):
    regularizar_tickets_nao_utilizados()
    garantir_dias()  # gera os próximos cardápios se o servidor está no ar há semanas
    with closing(connect()) as db:
        buscar_usuario(user_id, db)
        hoje = agora_local().date()
        segunda = hoje - timedelta(days=hoje.weekday())
        semana_atual = [segunda + timedelta(days=i) for i in range(5)]
        datas = sorted(set(semana_atual + dias_exibicao(hoje)))
        return [montar_dia(db, buscar_dia(db, day.isoformat())) for day in datas]


def listar_dias_admin(admin_id):
    """O administrador enxerga 70 dias e pode divulgar refeições futuras."""
    regularizar_tickets_nao_utilizados()
    garantir_dias()
    with closing(connect()) as db:
        exigir_administrador(db, admin_id)
        hoje = agora_local().date()
        calendario = (hoje + timedelta(days=i) for i in range(70))
        return [montar_dia(db, buscar_dia(db, d.isoformat()))
                for d in calendario if d.weekday() < 5]


def listar_meus_tickets(user_id):
    regularizar_tickets_nao_utilizados()
    with closing(connect()) as db:
        buscar_usuario(user_id, db)
        return [dict(row) for row in db.execute(
            "SELECT id, data_refeicao AS date, situacao AS status, preco_centavos AS price_cents, criado_em AS created_at, data_original AS original_date, quantidade_remarcacoes AS rescheduled_count, motivo_cancelamento AS cancel_reason FROM tickets WHERE usuario_id=? ORDER BY data_refeicao DESC,id DESC", (user_id,)).fetchall()]


def comprar_ticket(user_id, meal_date):
    regularizar_tickets_nao_utilizados()
    try:
        day_date = date.fromisoformat(meal_date)
    except (ValueError, TypeError):
        raise ErroNegocio("Data inválida.")
    with transacao() as db:
        exigir_aluno(db, user_id)
        row = buscar_dia(db, meal_date)
        day = montar_dia(db, row)
        exigir(day['available'], day['reason'], "FAILED_PRECONDITION")
        exists = db.execute("SELECT 1 FROM tickets WHERE usuario_id=? AND data_refeicao=? AND situacao IN ('ATIVO','UTILIZADO')", (user_id,meal_date)).fetchone()
        exigir(not exists, "Você já possui um ticket para esta data.", "ALREADY_EXISTS")
        exigir(consultar_saldo(db, user_id) >= PRECO_TICKET_CENTAVOS, "Saldo insuficiente para esta compra.", "FAILED_PRECONDITION")
        created = formatar_utc()
        cur = db.execute("INSERT INTO tickets(usuario_id,data_refeicao,preco_centavos,criado_em,data_original) VALUES(?,?,?,?,?)",
                         (user_id,meal_date,PRECO_TICKET_CENTAVOS,created,meal_date))
        ticket_id = cur.lastrowid
        db.execute("UPDATE carteiras SET saldo_centavos=saldo_centavos-? WHERE usuario_id=?", (PRECO_TICKET_CENTAVOS,user_id))
        db.execute("INSERT INTO movimentacoes_carteira(usuario_id,tipo,valor_centavos,ticket_id,criado_em) VALUES(?,'COMPRA',?,?,?)",
                   (user_id, -PRECO_TICKET_CENTAVOS,ticket_id,created))
        return (dict(id=ticket_id,date=meal_date,status='ATIVO',price_cents=PRECO_TICKET_CENTAVOS,created_at=created),consultar_saldo(db,user_id))



def comprar_carrinho(user_id, meal_dates):
    """Compra todas as datas numa transação; falhas fazem rollback."""
    regularizar_tickets_nao_utilizados()
    exigir(isinstance(meal_dates, (list, tuple)) and 1 <= len(meal_dates) <= 5,
           "Selecione entre 1 e 5 datas para o pedido.")
    exigir(all(isinstance(d, str) for d in meal_dates), "Datas inválidas.")
    exigir(len(set(meal_dates)) == len(meal_dates), "O carrinho contém datas repetidas.")
    try:
        normalized = [date.fromisoformat(d).isoformat() for d in meal_dates]
    except ValueError:
        raise ErroNegocio("Uma das datas informadas é inválida.")
    exigir(normalized == list(meal_dates), "Formato de data inválido.")

    with transacao() as db:
        exigir_aluno(db, user_id)
        total_cents = PRECO_TICKET_CENTAVOS * len(normalized)
        exigir(consultar_saldo(db, user_id) >= total_cents,
               "Saldo insuficiente para finalizar o carrinho.", "FAILED_PRECONDITION")

        for day_string in normalized:
            day = montar_dia(db, buscar_dia(db, day_string))
            exigir(day['available'], f"{day_string}: {day['reason']}", "FAILED_PRECONDITION")
            exists = db.execute(
                "SELECT 1 FROM tickets WHERE usuario_id=? AND data_refeicao=? "
                "AND situacao IN ('ATIVO','UTILIZADO')", (user_id, day_string)
            ).fetchone()
            exigir(not exists, f"Você já possui um ticket para {day_string}.", "ALREADY_EXISTS")

        issued = []
        created = formatar_utc()
        for day_string in normalized:
            cur = db.execute(
                "INSERT INTO tickets(usuario_id,data_refeicao,preco_centavos,criado_em,data_original) "
                "VALUES(?,?,?,?,?)", (user_id, day_string, PRECO_TICKET_CENTAVOS, created,day_string)
            )
            ticket_id = cur.lastrowid
            issued.append(dict(id=ticket_id, date=day_string, status='ATIVO',
                               price_cents=PRECO_TICKET_CENTAVOS, created_at=created))
            db.execute(
                "INSERT INTO movimentacoes_carteira(usuario_id,tipo,valor_centavos,ticket_id,criado_em) "
                "VALUES(?,'COMPRA',?,?,?)",
                (user_id, -PRECO_TICKET_CENTAVOS, ticket_id, created)
            )
        db.execute("UPDATE carteiras SET saldo_centavos=saldo_centavos-? WHERE usuario_id=?",
                   (total_cents, user_id))
        return issued, consultar_saldo(db, user_id)


def cancelar_ticket(user_id, ticket_id):
    regularizar_tickets_nao_utilizados()
    with transacao() as db:
        exigir_aluno(db, user_id)
        ticket = db.execute("SELECT * FROM tickets WHERE id=? AND usuario_id=?",(ticket_id,user_id)).fetchone()
        exigir(ticket is not None, "Ticket não encontrado.", "NOT_FOUND")
        exigir(ticket['situacao']=='ATIVO', "Este ticket já foi cancelado ou utilizado.", "FAILED_PRECONDITION")
        day = buscar_dia(db, ticket['data_refeicao'])
        exigir(agora_local() < limite_compra(date.fromisoformat(ticket['data_refeicao']),day['horario_almoco']),
               'Prazo de cancelamento encerrado (1 hora antes do almoço).', 'FAILED_PRECONDITION')
        db.execute("UPDATE tickets SET situacao='CANCELADO',cancelado_em=? WHERE id=?",(formatar_utc(),ticket_id))
        db.execute("UPDATE carteiras SET saldo_centavos=saldo_centavos+? WHERE usuario_id=?",(ticket['preco_centavos'],user_id))
        db.execute("INSERT INTO movimentacoes_carteira(usuario_id,tipo,valor_centavos,ticket_id,criado_em) VALUES(?,'ESTORNO',?,?,?)",
                   (user_id,ticket['preco_centavos'],ticket_id,formatar_utc()))
        return consultar_saldo(db,user_id)


def atualizar_dia(admin_id, meal_date, principal, acompanhamento, salada, sobremesa, lunch_time, capacity, enabled):
    regularizar_tickets_nao_utilizados()
    try:
        d = date.fromisoformat(meal_date)
        hour, minute = map(int,lunch_time.split(':'))
        exigir(0 <= hour <= 23 and 0 <= minute <= 59 and len(lunch_time)==5, 'Horário inválido.')
    except (ValueError,TypeError):
        raise ErroNegocio('Data ou horário inválido.')
    exigir(d >= agora_local().date(), 'Não edite datas passadas.')
    exigir(0 <= capacity <= CAPACIDADE_MAXIMA, 'A capacidade deve estar entre 0 e 400.')
    for value in [principal,acompanhamento,salada,sobremesa]:
        exigir(len(value.strip()) in range(1,241) and value.strip()!='Ainda não divulgado', 'Preencha os quatro campos do cardápio (máximo 240 caracteres).')
    with transacao() as db:
        exigir_administrador(db, admin_id)
        current = buscar_dia(db,meal_date)
        occupied = montar_dia(db,current)['occupied']
        exigir(capacity >= occupied, f'Já existem {occupied} tickets emitidos nesta data.', 'FAILED_PRECONDITION')
        db.execute("""UPDATE dias SET principal=?, acompanhamento=?, salada=?, sobremesa=?,
                    horario_almoco=?, capacidade=?, ativo=?, publicado=1 WHERE data=?""",
                   (principal.strip(),acompanhamento.strip(),salada.strip(),sobremesa.strip(),
                    lunch_time,capacity,int(enabled),meal_date))
        return montar_dia(db,buscar_dia(db,meal_date))


def estatisticas_administrativas(admin_id):
    regularizar_tickets_nao_utilizados()
    with closing(connect()) as db:
        exigir_administrador(db,admin_id)
        def count(sql): return db.execute(sql).fetchone()[0]
        return dict(users=count("SELECT COUNT(*) FROM usuarios WHERE perfil='ALUNO'"),
                    tickets_active=count("SELECT COUNT(*) FROM tickets WHERE situacao='ATIVO'"),
                    tickets_used=count("SELECT COUNT(*) FROM tickets WHERE situacao='UTILIZADO'"),
                    tickets_cancelled=count("SELECT COUNT(*) FROM tickets WHERE situacao='CANCELADO'"))
