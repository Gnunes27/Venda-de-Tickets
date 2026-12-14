#Prepara as permissões do volume persistente
import os
import pwd
import sys

USUARIO = "appuser"


def _acertar_dono(caminho, uid, gid):
    info = os.lstat(caminho)
    if info.st_uid != uid or info.st_gid != gid:
        os.lchown(caminho, uid, gid)


def preparar_pasta_de_dados(uid, gid):
    """Garante que a pasta do banco exista e pertença ao usuário do serviço."""
    caminho_banco = os.environ.get("DB_PATH", "")
    if not caminho_banco:
        return  # container sem banco (ex.: gateway web)
    pasta = os.path.dirname(os.path.abspath(caminho_banco))
    os.makedirs(pasta, exist_ok=True)
    for raiz, pastas, arquivos in os.walk(pasta):
        _acertar_dono(raiz, uid, gid)
        for nome in pastas + arquivos:
            _acertar_dono(os.path.join(raiz, nome), uid, gid)


def main():
    comando = sys.argv[1:]
    if not comando:
        raise SystemExit("Uso: python -m backend.entrypoint <comando> [argumentos]")
    if os.getuid() == 0:
        usuario = pwd.getpwnam(USUARIO)
        preparar_pasta_de_dados(usuario.pw_uid, usuario.pw_gid)
        os.setgroups([])
        os.setgid(usuario.pw_gid)
        os.setuid(usuario.pw_uid)
        os.environ["HOME"] = usuario.pw_dir
    os.execvp(comando[0], comando)


if __name__ == "__main__":
    main()
