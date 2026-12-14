"""Health check do Docker: só considera o gRPC pronto após abrir o canal."""
import os
import grpc


def main():
    with grpc.insecure_channel(os.getenv('GRPC_TARGET','localhost:50051')) as channel:
        grpc.channel_ready_future(channel).result(timeout=4)


if __name__=='__main__':main()
