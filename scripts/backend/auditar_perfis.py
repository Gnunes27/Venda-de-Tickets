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
        for row in db.execute('SELECT role, COUNT(*) AS total FROM users GROUP BY role ORDER BY role'):
            print(f"  {row['role']}: {row['total']}")
        if args.admins:
            print('Contas administrativas:')
            for row in db.execute("SELECT id, email FROM users WHERE role='ADMIN' ORDER BY id"):
                print(f"  ID {row['id']}: {row['email']}")
    finally:
        db.close()


if __name__ == '__main__':
    main()
