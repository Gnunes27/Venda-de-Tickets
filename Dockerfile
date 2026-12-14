FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY tests/ ./tests/
# Classes gRPC geradas a partir do contrato .proto.
RUN python -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. backend/contracts/tickets.proto
RUN useradd --uid 10001 --create-home appuser && mkdir -p /data && chown appuser:appuser /data
# Corrige permissões do volume ao iniciar e executa como usuário sem privilégios.
EXPOSE 8080 50051
ENTRYPOINT ["python","-m","backend.entrypoint"]
CMD ["python","-m","backend.grpc_server"]
