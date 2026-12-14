"""Comprova migração de bancos publicados anteriormente, sem perder registros."""

import sqlite3
from datetime import timedelta

from backend import database, domain


def test_migracao_de_banco_legado_com_dados(tmp_path, monkeypatch):
    caminho = tmp_path / 'existente.sqlite3'
    monkeypatch.setattr(database, 'CAMINHO_BANCO', str(caminho))
    data = (database.agora_local().date() + timedelta(days=8)).isoformat()
    hash_senha = domain.gerar_hash_senha('senha-do-aluno-123')
    banco = sqlite3.connect(caminho)
    banco.execute('PRAGMA foreign_keys=ON')
    banco.executescript('''
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
            matricula TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'ALUNO', first_login_at TEXT
        );
        CREATE TABLE wallets (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            balance_cents INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE days (
            date TEXT PRIMARY KEY, principal TEXT NOT NULL,
            acompanhamento TEXT NOT NULL, salada TEXT NOT NULL, sobremesa TEXT NOT NULL,
            lunch_time TEXT NOT NULL DEFAULT '12:00', capacity INTEGER NOT NULL DEFAULT 400,
            enabled INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
            meal_date TEXT NOT NULL REFERENCES days(date), status TEXT NOT NULL DEFAULT 'ATIVO',
            price_cents INTEGER NOT NULL, created_at TEXT NOT NULL, cancelled_at TEXT
        );
        CREATE UNIQUE INDEX unique_active_ticket ON tickets(user_id, meal_date)
            WHERE status IN ('ATIVO','UTILIZADO');
        CREATE INDEX tickets_by_day ON tickets(meal_date,status);
        CREATE TABLE wallet_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
            kind TEXT NOT NULL, amount_cents INTEGER NOT NULL,
            ticket_id INTEGER REFERENCES tickets(id), created_at TEXT NOT NULL
        );
    ''')
    banco.execute('INSERT INTO users(id,name,email,matricula,password_hash,role) VALUES(1,?,?,?,?,?)',
                  ('Aluno Existente', 'antigo@example.test', 'MAT001', hash_senha, 'ALUNO'))
    banco.execute('INSERT INTO users(id,name,email,matricula,password_hash,role) VALUES(2,?,?,?,?,?)',
                  ('Admin Existente', 'gestor@example.test', 'ADM001', hash_senha, 'ADMIN'))
    banco.execute('INSERT INTO wallets(user_id,balance_cents) VALUES(1,2500)')
    banco.execute('INSERT INTO wallets(user_id,balance_cents) VALUES(2,0)')
    banco.execute('INSERT INTO days(date,principal,acompanhamento,salada,sobremesa) VALUES(?,?,?,?,?)',
                  (data, 'Macarronada especial', 'Arroz', 'Tomate', 'Abacaxi'))
    banco.execute('INSERT INTO tickets(id,user_id,meal_date,status,price_cents,created_at) VALUES(10,1,?,"ATIVO",500,?)',
                  (data, '2026-11-01T12:00:00+00:00'))
    banco.execute('INSERT INTO wallet_transactions(user_id,kind,amount_cents,ticket_id,created_at) VALUES(1,"COMPRA",-500,10,?)',
                  ('2026-11-01T12:00:00+00:00',))
    banco.commit()
    banco.close()

    database.inicializar_banco()
    with database.connect() as banco:
        nomes = {r['name'] for r in banco.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {'usuarios', 'carteiras', 'dias', 'tickets', 'movimentacoes_carteira'} <= nomes
        assert not {'users', 'wallets', 'days', 'wallet_transactions'} & nomes
        assert {'nome', 'senha_hash', 'perfil'} <= database._colunas(banco, 'usuarios')
        assert {'data_refeicao', 'situacao', 'quantidade_remarcacoes'} <= database._colunas(banco, 'tickets')
        assert banco.execute('PRAGMA foreign_key_check').fetchall() == []
        assert banco.execute('SELECT saldo_centavos FROM carteiras WHERE usuario_id=1').fetchone()[0] == 2500
        assert banco.execute('SELECT id, data_refeicao, situacao FROM tickets WHERE id=10').fetchone()['situacao'] == 'ATIVO'
        assert banco.execute('SELECT principal FROM dias WHERE data=?', (data,)).fetchone()[0] == 'Macarronada especial'
    assert (tmp_path / 'existente.antes_migracao.sqlite3').is_file()
    assert domain.autenticar_usuario('antigo@example.test', 'senha-do-aluno-123')['role'] == 'ALUNO'
    assert domain.autenticar_usuario('gestor@example.test', 'senha-do-aluno-123')['role'] == 'ADMIN'

    # A segunda inicialização não migra ou credita valores novamente.
    database.inicializar_banco()
    with database.connect() as banco:
        assert banco.execute('SELECT COUNT(*) FROM tickets WHERE id=10').fetchone()[0] == 1
        assert banco.execute('SELECT saldo_centavos FROM carteiras WHERE usuario_id=1').fetchone()[0] == 2500
        assert banco.execute('PRAGMA foreign_key_check').fetchall() == []


def test_esquema_novo_ja_nasce_em_portugues(tmp_path, monkeypatch):
    monkeypatch.setattr(database, 'CAMINHO_BANCO', str(tmp_path / 'novo.sqlite3'))
    database.inicializar_banco()
    with database.connect() as banco:
        tabelas = {r['name'] for r in banco.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {'usuarios', 'carteiras', 'dias', 'tickets', 'movimentacoes_carteira'} <= tabelas
        assert 'users' not in tabelas
        assert 'usuario_id' in database._colunas(banco, 'movimentacoes_carteira')
