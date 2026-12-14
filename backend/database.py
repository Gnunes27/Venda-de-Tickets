"""Persistência SQLite, migração não destrutiva e calendário de refeições."""

import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

FUSO = ZoneInfo('America/Sao_Paulo')
CAMINHO_BANCO = os.environ.get('DB_PATH', './data/tickets.sqlite3')
PRECO_TICKET_CENTAVOS = 500
CAPACIDADE_MAXIMA = 400
SALDO_INICIAL_CENTAVOS = 3000

CARDAPIO_NAO_DIVULGADO = 'Ainda não divulgado'
SUCOS = ('Laranja', 'Acerola', 'Maracujá', 'Goiaba', 'Uva', 'Caju', 'Manga', 'Abacaxi')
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

# Identificadores SQL em português. Valores do contrato gRPC/HTTP permanecem estáveis.
TABELAS_LEGADAS = {
    'users': 'usuarios',
    'wallets': 'carteiras',
    'days': 'dias',
    'tickets': 'tickets',
    'wallet_transactions': 'movimentacoes_carteira',
}
COLUNAS_LEGADAS = {
    'usuarios': {'name': 'nome', 'password_hash': 'senha_hash',
                 'role': 'perfil', 'first_login_at': 'primeiro_login_em'},
    'carteiras': {'user_id': 'usuario_id', 'balance_cents': 'saldo_centavos'},
    'dias': {'date': 'data', 'lunch_time': 'horario_almoco',
             'capacity': 'capacidade', 'enabled': 'ativo', 'published': 'publicado'},
    'tickets': {'user_id': 'usuario_id', 'meal_date': 'data_refeicao',
                'status': 'situacao', 'price_cents': 'preco_centavos',
                'created_at': 'criado_em', 'cancelled_at': 'cancelado_em',
                'original_meal_date': 'data_original',
                'rescheduled_count': 'quantidade_remarcacoes',
                'cancel_reason': 'motivo_cancelamento', 'used_at': 'utilizado_em'},
    'movimentacoes_carteira': {'user_id': 'usuario_id', 'kind': 'tipo',
                                'amount_cents': 'valor_centavos', 'created_at': 'criado_em'},
}


def suco_do_dia(dia):
    return SUCOS[(dia.toordinal() * 3) % len(SUCOS)]


def cardapio_automatico(dia):
    return CARDAPIOS[dia.toordinal() % len(CARDAPIOS)]


def agora_local():
    return datetime.now(FUSO)


def connect():
    Path(CAMINHO_BANCO).parent.mkdir(parents=True, exist_ok=True)
    conexao = sqlite3.connect(CAMINHO_BANCO, timeout=15, isolation_level=None)
    conexao.row_factory = sqlite3.Row
    conexao.execute('PRAGMA foreign_keys=ON')
    conexao.execute('PRAGMA busy_timeout=15000')
    return conexao


@contextmanager
def transacao():
    conexao = connect()
    try:
        conexao.execute('BEGIN IMMEDIATE')
        yield conexao
        conexao.commit()
    except Exception:
        conexao.rollback()
        raise
    finally:
        conexao.close()


def _tabelas(conexao):
    return {r['name'] for r in conexao.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _colunas(conexao, tabela):
    return {r['name'] for r in conexao.execute(f'PRAGMA table_info({tabela})')}


def _completar_campos_antigos(conexao):
    """Prepara bancos mais antigos antes de renomear suas colunas."""
    if 'days' in _tabelas(conexao) and 'published' not in _colunas(conexao, 'days'):
        conexao.execute('ALTER TABLE days ADD COLUMN published INTEGER NOT NULL DEFAULT 0')
        exemplos_antigos = (
            ('Frango grelhado', 'Arroz, feijão e purê', 'Alface e tomate', 'Banana'),
            ('Carne de panela', 'Arroz, feijão e macarrão', 'Cenoura e repolho', 'Melancia'),
            ('Omelete com queijo', 'Arroz, feijão e abóbora', 'Salada verde', 'Laranja'),
            ('Frango ao molho', 'Arroz, feijão e farofa', 'Beterraba', 'Maçã'),
            ('Carne moída', 'Arroz, feijão e batata', 'Alface e tomate', 'Mamão'),
        )
        for linha in conexao.execute('SELECT * FROM days').fetchall():
            indice = date.fromisoformat(linha['date']).weekday()
            anterior = exemplos_antigos[indice] if indice < 5 else None
            dados = tuple(linha[c] for c in ('principal', 'acompanhamento', 'salada', 'sobremesa'))
            if dados != anterior and not all(valor == CARDAPIO_NAO_DIVULGADO for valor in dados):
                conexao.execute('UPDATE days SET published=1 WHERE date=?', (linha['date'],))

    if 'tickets' in _tabelas(conexao):
        for nome, declaracao in (
            ('original_meal_date', 'TEXT'),
            ('rescheduled_count', 'INTEGER NOT NULL DEFAULT 0'),
            ('cancel_reason', 'TEXT'),
            ('used_at', 'TEXT'),
        ):
            if nome not in _colunas(conexao, 'tickets') and COLUNAS_LEGADAS['tickets'][nome] not in _colunas(conexao, 'tickets'):
                conexao.execute(f'ALTER TABLE tickets ADD COLUMN {nome} {declaracao}')


def _migrar_banco_legado(conexao):
    """ALTER TABLE preserva registros, IDs, índices, chaves estrangeiras e carteiras."""
    conexao.execute('BEGIN IMMEDIATE')
    try:
        _completar_campos_antigos(conexao)
        existentes = _tabelas(conexao)
        for antigo, novo in TABELAS_LEGADAS.items():
            if antigo == novo or antigo not in existentes:
                continue
            if novo in existentes:
                raise RuntimeError(f'Banco contém simultaneamente {antigo} e {novo}; migração interrompida.')
            conexao.execute(f'ALTER TABLE {antigo} RENAME TO {novo}')
            existentes.remove(antigo)
            existentes.add(novo)
        for tabela, conversoes in COLUNAS_LEGADAS.items():
            if tabela not in existentes:
                continue
            colunas = _colunas(conexao, tabela)
            for antigo, novo in conversoes.items():
                if antigo not in colunas:
                    continue
                if novo in colunas:
                    raise RuntimeError(f'Colunas duplicadas em {tabela}: {antigo} e {novo}.')
                conexao.execute(f'ALTER TABLE {tabela} RENAME COLUMN {antigo} TO {novo}')
                colunas.remove(antigo)
                colunas.add(novo)
        conexao.commit()
    except Exception:
        conexao.rollback()
        raise


def _completar_campos_atuais(conexao):
    # Também recupera uma instalação que veio de uma versão sem os campos novos.
    if 'publicado' not in _colunas(conexao, 'dias'):
        conexao.execute('ALTER TABLE dias ADD COLUMN publicado INTEGER NOT NULL DEFAULT 0')
    for nome, declaracao in (
        ('data_original', 'TEXT'),
        ('quantidade_remarcacoes', 'INTEGER NOT NULL DEFAULT 0'),
        ('motivo_cancelamento', 'TEXT'),
        ('utilizado_em', 'TEXT'),
    ):
        if nome not in _colunas(conexao, 'tickets'):
            conexao.execute(f'ALTER TABLE tickets ADD COLUMN {nome} {declaracao}')
    conexao.execute('UPDATE tickets SET data_original=data_refeicao WHERE data_original IS NULL')


def _salvar_copia_antes_da_migracao(conexao):
    """Uma cópia consistente é mantida no volume antes de mudar o esquema antigo."""
    if 'users' not in _tabelas(conexao):
        return
    origem = Path(CAMINHO_BANCO)
    copia = origem.with_name(origem.stem + '.antes_migracao' + origem.suffix)
    if copia.exists():
        return
    with sqlite3.connect(copia) as destino:
        conexao.backup(destino)
    os.chmod(copia, 0o600)


def inicializar_banco():
    conexao = connect()
    try:
        conexao.execute('PRAGMA journal_mode=WAL')
        _salvar_copia_antes_da_migracao(conexao)
        _migrar_banco_legado(conexao)
        conexao.executescript('''
        CREATE TABLE IF NOT EXISTS usuarios (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          nome TEXT NOT NULL,
          email TEXT NOT NULL UNIQUE,
          matricula TEXT NOT NULL UNIQUE,
          senha_hash TEXT NOT NULL,
          perfil TEXT NOT NULL DEFAULT 'ALUNO' CHECK(perfil IN ('ALUNO','ADMIN')),
          primeiro_login_em TEXT
        );
        CREATE TABLE IF NOT EXISTS carteiras (
          usuario_id INTEGER PRIMARY KEY REFERENCES usuarios(id) ON DELETE CASCADE,
          saldo_centavos INTEGER NOT NULL DEFAULT 0 CHECK(saldo_centavos >= 0)
        );
        CREATE TABLE IF NOT EXISTS dias (
          data TEXT PRIMARY KEY,
          principal TEXT NOT NULL,
          acompanhamento TEXT NOT NULL,
          salada TEXT NOT NULL,
          sobremesa TEXT NOT NULL,
          horario_almoco TEXT NOT NULL DEFAULT '12:00',
          capacidade INTEGER NOT NULL DEFAULT 400 CHECK(capacidade BETWEEN 0 AND 400),
          ativo INTEGER NOT NULL DEFAULT 1 CHECK(ativo IN (0,1)),
          publicado INTEGER NOT NULL DEFAULT 0 CHECK(publicado IN (0,1))
        );
        CREATE TABLE IF NOT EXISTS tickets (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
          data_refeicao TEXT NOT NULL REFERENCES dias(data),
          situacao TEXT NOT NULL DEFAULT 'ATIVO' CHECK(situacao IN ('ATIVO','CANCELADO','UTILIZADO')),
          preco_centavos INTEGER NOT NULL,
          criado_em TEXT NOT NULL,
          cancelado_em TEXT,
          data_original TEXT,
          quantidade_remarcacoes INTEGER NOT NULL DEFAULT 0,
          motivo_cancelamento TEXT,
          utilizado_em TEXT
        );
        CREATE TABLE IF NOT EXISTS movimentacoes_carteira (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          usuario_id INTEGER NOT NULL REFERENCES usuarios(id),
          tipo TEXT NOT NULL,
          valor_centavos INTEGER NOT NULL,
          ticket_id INTEGER REFERENCES tickets(id),
          criado_em TEXT NOT NULL
        );
        DROP INDEX IF EXISTS unique_active_ticket;
        DROP INDEX IF EXISTS tickets_by_day;
        CREATE UNIQUE INDEX IF NOT EXISTS indice_ticket_unico
          ON tickets(usuario_id, data_refeicao) WHERE situacao IN ('ATIVO','UTILIZADO');
        CREATE INDEX IF NOT EXISTS indice_tickets_por_dia ON tickets(data_refeicao,situacao);
        ''')
        _completar_campos_atuais(conexao)
        for linha in conexao.execute('SELECT data FROM dias WHERE publicado=0').fetchall():
            dia = date.fromisoformat(linha['data'])
            if dia.weekday() < 5:
                principal, acompanhamento, salada, sobremesa = cardapio_automatico(dia)
                conexao.execute('''UPDATE dias SET principal=?, acompanhamento=?, salada=?,
                    sobremesa=?, publicado=1 WHERE data=?''',
                    (principal, acompanhamento, salada, sobremesa, linha['data']))
    finally:
        conexao.close()
    popular_dias()
    regularizar_saldo_inicial()


def adicionar_datas(conexao, datas):
    for dia in datas:
        if dia.weekday() >= 5:
            continue
        principal, acompanhamento, salada, sobremesa = cardapio_automatico(dia)
        conexao.execute('''INSERT OR IGNORE INTO dias
            (data, principal, acompanhamento, salada, sobremesa,
             horario_almoco, capacidade, ativo, publicado)
            VALUES (?, ?, ?, ?, ?, '12:00', 400, 1, 1)''',
            (dia.isoformat(), principal, acompanhamento, salada, sobremesa))


def popular_dias():
    hoje = agora_local().date()
    with transacao() as conexao:
        segunda = hoje - timedelta(days=hoje.weekday())
        datas = [segunda + timedelta(days=i) for i in range(5)]
        datas += [hoje + timedelta(days=i) for i in range(70)]
        adicionar_datas(conexao, datas)


def garantir_dias(margem_dias=63):
    with connect() as conexao:
        ultimo = conexao.execute('SELECT MAX(data) FROM dias').fetchone()[0]
    limite = agora_local().date() + timedelta(days=margem_dias)
    if ultimo is None or date.fromisoformat(ultimo) < limite:
        popular_dias()


def regularizar_saldo_inicial():
    with transacao() as conexao:
        alunos = conexao.execute('''SELECT u.id FROM usuarios AS u
            JOIN carteiras AS c ON c.usuario_id = u.id
            WHERE u.perfil='ALUNO' AND c.saldo_centavos=0
            AND NOT EXISTS (SELECT 1 FROM movimentacoes_carteira AS m WHERE m.usuario_id=u.id)
            AND NOT EXISTS (SELECT 1 FROM tickets AS t WHERE t.usuario_id=u.id)''').fetchall()
        for aluno in alunos:
            uid = aluno['id']
            conexao.execute('UPDATE carteiras SET saldo_centavos=? WHERE usuario_id=?',
                            (SALDO_INICIAL_CENTAVOS, uid))
            conexao.execute('''INSERT INTO movimentacoes_carteira
                (usuario_id,tipo,valor_centavos,criado_em) VALUES(?,?,?,?)''',
                (uid, 'SALDO_INICIAL', SALDO_INICIAL_CENTAVOS, agora_local().isoformat()))
