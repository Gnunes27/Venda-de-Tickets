"""Utilitário para criar um administrador SEM deixar senhas no código-fonte."""
import argparse
import getpass
import uuid
from .database import inicializar_banco, transacao
from .domain import gerar_hash_senha


def main():
    parser=argparse.ArgumentParser(description='Criar uma conta de administrador')
    parser.add_argument('--email',required=True)
    parser.add_argument('--nome',default='Administrador')
    args=parser.parse_args()
    password=getpass.getpass('Escolha uma senha (mínimo 8 caracteres): ')
    if len(password)<8: raise SystemExit('A senha é curta demais.')
    inicializar_banco()
    with transacao() as db:
        db.execute("INSERT INTO usuarios(nome,email,matricula,senha_hash,perfil) VALUES(?,?,?,?, 'ADMIN')",
                   (args.nome,args.email.strip().lower(),'ADMIN-'+uuid.uuid4().hex[:12],gerar_hash_senha(password)))
        user_id=db.execute('SELECT last_insert_rowid()').fetchone()[0]
        db.execute('INSERT INTO carteiras(usuario_id,saldo_centavos) VALUES(?,0)',(user_id,))
    print('Administrador criado:',args.email)


if __name__=='__main__':main()
