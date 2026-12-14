"""Consulta os perfis reais persistidos no SQLite, sem modificar usuários."""
import argparse
from .database import connect


def main():
    parser = argparse.ArgumentParser(description='Auditar os papéis de usuário')
    parser.add_argument('--admins', action='store_true', help='Listar apenas contas administrativas')
    args = parser.parse_args()
    db = connect()
    try:
        print('Totais por perfil:')
        for row in db.execute('SELECT perfil, COUNT(*) AS total FROM usuarios GROUP BY perfil ORDER BY perfil'):
            print(f"  {row['perfil']}: {row['total']}")
        if args.admins:
            print('Contas administrativas:')
            for row in db.execute("SELECT id, email FROM usuarios WHERE perfil='ADMIN' ORDER BY id"):
                print(f"  ID {row['id']}: {row['email']}")
    finally:
        db.close()


if __name__ == '__main__':
    main()
