FROM python:3.12-slim

WORKDIR /app

RUN pip install uv

COPY . .

RUN uv sync

EXPOSE 8100

# knowledge/ (Knowledge Package) はビルドコンテキストから除外している
# (.dockerignore参照)。WindowsのOneDrive依存のingestパイプラインでのみ
# 生成でき、EC2上のコンテナでは再生成できないため、イメージに焼き込むのではなく
# デプロイ時にホスト側のディレクトリをbind mountして渡す運用を前提にしている
# (deployment/リポジトリのcompose.prod.yaml参照)。
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8100/health', timeout=3)" || exit 1

CMD ["uv", "run", "legal-knowledge-builder", "serve", "--host", "0.0.0.0"]
