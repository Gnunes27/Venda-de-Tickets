"""Healthcheck HTTP local do gateway Flask, sem ferramentas extras no container."""
from urllib.request import urlopen


def main():
    with urlopen('http://127.0.0.1:8080/api/health', timeout=3) as resposta:
        if resposta.status != 200:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
