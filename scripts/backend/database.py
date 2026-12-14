
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Sao_Paulo")
CAMINHO_BANCO = os.environ.get("DB_PATH", "./data/tickets.sqlite3")
PRECO_TICKET_CENTAVOS = 500 # R$ 5,00
CAPACIDADE_MAXIMA = 400
SALDO_INICIAL_CENTAVOS = 3000  # R$ 30,00

CARDAPIO_NAO_DIVULGADO = 'Ainda não divulgado'
SUCOS = ('Laranja', 'Acerola', 'Maracujá', 'Goiaba', 'Uva', 'Caju', 'Manga', 'Abacaxi')

def suco_do_dia(dia):
    return SUCOS[(dia.toordinal() * 3) % len(SUCOS)]

CARDAPIOS = (
    ('Frango grelhado', 'Arroz branco, feijão carioca e purê de batata', 'Alface e tomate', 'Banana'),
    ('Carne de panela', 'Arroz, feijão e batatas assadas', 'Cenoura e repolho', 'Melancia'),
    ('Omelete de legumes', 'Arroz, feijão e abóbora', 'Folhas verdes', 'Laranja'),
    ('Frango ao molho', 'Arroz, feijão e farofa', 'Beterraba ralada', 'Maçã'),
    ('Carne moída refogada', 'Arroz, feijão e legumes cozidos', 'Alface e cenoura', 'Mamão'),
    ('Peixe assado', 'Arroz, feijão e batata-doce', 'Alface e tomate', 'Melão'),
    ('Macarrão com frango', 'Feijão e legumes ao vapor', 'Pepino e tomate', 'Banana'),
    ('Frango desfiado', 'Arroz, feijão e farofa', 'Repolho e cenoura', 'Maçã'),
)


def cardapio_automatico(dia):
    return CARDAPIOS[dia.toordinal() % len(CARDAPIOS)]


def agora_local():
    return datetime.now(FUSO)


def connect():
    Path(CAMINHO_BANCO).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(CAMINHO_BANCO, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=15000")
    return db


@contextmanager
def transacao():
    #Uma única transação para atualizar ticket, saldo e extrato de forma atômica.
    db = connect()
    try:
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def inicializar_banco():
    db = connect()
    try:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
          matricula TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
          role TEXT NOT NULL DEFAULT 'ALUNO' CHECK(role IN ('ALUNO','ADMIN')),
          first_login_at TEXT
        );
        CREATE TABLE IF NOT EXISTS wallets (
          user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
          balance_cents INTEGER NOT NULL DEFAULT 0 CHECK(balance_cents >= 0)
        );
        CREATE TABLE IF NOT EXISTS days (
          date TEXT PRIMARY KEY,
          principal TEXT NOT NULL,
          acompanhamento TEXT NOT NULL,
          salada TEXT NOT NULL,
          sobremesa TEXT NOT NULL,
          lunch_time TEXT NOT NULL DEFAULT '12:00',
          capacity INTEGER NOT NULL DEFAULT 400 CHECK(capacity BETWEEN 0 AND 400),
          enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
          published INTEGER NOT NULL DEFAULT 0 CHECK(published IN (0,1))
        );
        CREATE TABLE IF NOT EXISTS tickets (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id),
          meal_date TEXT NOT NULL REFERENCES days(date),
          status TEXT NOT NULL DEFAULT 'ATIVO' CHECK(status IN ('ATIVO','CANCELADO','UTILIZADO')),
          price_cents INTEGER NOT NULL,
          created_at TEXT NOT NULL,
          cancelled_at TEXT,
          original_meal_date TEXT,
          rescheduled_count INTEGER NOT NULL DEFAULT 0,
          cancel_reason TEXT,
          used_at TEXT
        );
        -- Um ticket cancelado permite uma nova compra, mas um utilizado não.
        CREATE UNIQUE INDEX IF NOT EXISTS unique_active_ticket
          ON tickets(user_id, meal_date) WHERE status IN ('ATIVO','UTILIZADO');
        CREATE INDEX IF NOT EXISTS tickets_by_day ON tickets(meal_date,status);
        CREATE TABLE IF NOT EXISTS wallet_transactions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          user_id INTEGER NOT NULL REFERENCES users(id),
          kind TEXT NOT NULL,
          amount_cents INTEGER NOT NULL,
          ticket_id INTEGER REFERENCES tickets(id),
          created_at TEXT NOT NULL
        );
        """)
        cols_dias = {col['name'] for col in db.execute('PRAGMA table_info(days)')}
        if 'published' not in cols_dias:
            db.execute('ALTER TABLE days ADD COLUMN published INTEGER NOT NULL DEFAULT 0')
            for r in db.execute('SELECT * FROM days').fetchall():
                amostras_antigas = (
                    ('Frango grelhado', 'Arroz, feijão e purê', 'Alface e tomate', 'Banana'),
                    ('Carne de panela', 'Arroz, feijão e macarrão', 'Cenoura e repolho', 'Melancia'),
                    ('Omelete com queijo', 'Arroz, feijão e abóbora', 'Salada verde', 'Laranja'),
                    ('Frango ao molho', 'Arroz, feijão e farofa', 'Beterraba', 'Maçã'),
                    ('Carne moída', 'Arroz, feijão e batata', 'Alface e tomate', 'Mamão'),
                )
                indice = date.fromisoformat(r['date']).weekday()
                amostra = amostras_antigas[indice] if indice < 5 else None
                campos = (r['principal'], r['acompanhamento'], r['salada'], r['sobremesa'])
                if campos != amostra and not all(v == CARDAPIO_NAO_DIVULGADO for v in campos):
                    db.execute('UPDATE days SET published=1 WHERE date=?',(r['date'],))
        cols_ticket = {col['name'] for col in db.execute('PRAGMA table_info(tickets)')}
        for nome, declaracao in [
            ('original_meal_date', 'TEXT'),
            ('rescheduled_count', 'INTEGER NOT NULL DEFAULT 0'),
            ('cancel_reason', 'TEXT'),
            ('used_at', 'TEXT'),
        ]:
            if nome not in cols_ticket:
                db.execute(f'ALTER TABLE tickets ADD COLUMN {nome} {declaracao}')
        db.execute('UPDATE tickets SET original_meal_date=meal_date WHERE original_meal_date IS NULL')
        pendentes = db.execute('SELECT date FROM days WHERE published=0').fetchall()
        for linha in pendentes:
            dia = date.fromisoformat(linha['date'])
            if dia.weekday() >= 5:
                continue
            principal, acompanhamento, salada, sobremesa = cardapio_automatico(dia)
            db.execute('''UPDATE days SET principal=?, acompanhamento=?, salada=?,
                       sobremesa=?, published=1 WHERE date=?''',
                       (principal, acompanhamento, salada, sobremesa, linha['date']))
    finally:
        db.close()
    popular_dias()
    regularizar_saldo_inicial()


def adicionar_datas(db, datas):
    for dia in datas:
        if dia.weekday() >= 5:
            continue
        principal, acompanhamento, salada, sobremesa = cardapio_automatico(dia)
        db.execute("""INSERT OR IGNORE INTO days
            (date, principal, acompanhamento, salada, sobremesa,
             lunch_time, capacity, enabled, published)
            VALUES (?, ?, ?, ?, ?, '12:00', 400, 1, 1)""",
            (dia.isoformat(), principal, acompanhamento, salada, sobremesa))


def popular_dias():
    #Prepara 70 dias úteis 
    hoje = agora_local().date()
    with transacao() as db:
        segunda = hoje - timedelta(days=hoje.weekday())
        datas = [segunda + timedelta(days=i) for i in range(5)]
        datas += [hoje + timedelta(days=i) for i in range(70)]
        adicionar_datas(db, datas)


def garantir_dias(margem_dias=63):
    db = connect()
    try:
        ultimo = db.execute('SELECT MAX(date) FROM days').fetchone()[0]
    finally:
        db.close()
    limite = agora_local().date() + timedelta(days=margem_dias)
    if ultimo is None or date.fromisoformat(ultimo) < limite:
        popular_dias()


def regularizar_saldo_inicial():
    with transacao() as db:
        alunos = db.execute("""SELECT u.id FROM users AS u
            JOIN wallets AS w ON w.user_id = u.id
            WHERE u.role='ALUNO' AND w.balance_cents=0
            AND NOT EXISTS (SELECT 1 FROM wallet_transactions AS t WHERE t.user_id=u.id)
            AND NOT EXISTS (SELECT 1 FROM tickets AS t WHERE t.user_id=u.id)""").fetchall()
        for aluno in alunos:
            uid = aluno['id']
            db.execute('UPDATE wallets SET balance_cents=? WHERE user_id=?', (SALDO_INICIAL_CENTAVOS, uid))
            db.execute('INSERT INTO wallet_transactions(user_id,kind,amount_cents,created_at) VALUES(?,?,?,?)',
                       (uid,'SALDO_INICIAL',SALDO_INICIAL_CENTAVOS,datetime.now(FUSO).isoformat()))
