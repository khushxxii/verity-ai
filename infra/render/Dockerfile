# The whole backend in one container, for a free host that gives a demo a single small service.
# Everything in it is thrown away when the host stops it, which suits a demo whose workspaces are
# temporary. Anything that must keep data uses docker-compose.yml. See docs/DEMO.md.
#
# Build from the repository root: docker build -f infra/render/Dockerfile .
FROM python:3.12-slim-bookworm AS build
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY backend/pyproject.toml backend/uv.lock backend/README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM build AS model
COPY backend/docker/fetch_model.py ./
RUN .venv/bin/python fetch_model.py /model
# The vectors of the sample documents, so that a new guest does not wait for them.
COPY backend/evaluation/corpus ./demo
RUN DEMO__DOCUMENTS_PATH=demo EMBEDDING_MODEL_PATH=/model \
    .venv/bin/python -m verity.services.demo /vectors.json

FROM redis:7.4-bookworm AS redis

FROM pgvector/pgvector:pg17-bookworm
COPY --from=build /usr/local /usr/local
COPY --from=redis /usr/local/bin/redis-server /usr/local/bin/redis-server
# The PostgreSQL image has no trusted certificates, and calls to OpenAI are refused without them.
COPY --from=build /etc/ssl/certs/ca-certificates.crt /etc/ssl/certs/ca-certificates.crt
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY --from=model /model /model
COPY --from=model /vectors.json ./
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY backend/evaluation/corpus ./demo
COPY infra/render/prepare.sh infra/render/start.sh ./
RUN ldconfig && mkdir -p /data/files && chown -R postgres:postgres /data
ENV PATH=/app/.venv/bin:$PATH \
    PGDATA=/data/postgres \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DATABASE_URL="postgresql+psycopg://verity_app@/verity?host=/tmp" \
    REDIS_URL=redis://127.0.0.1:6379/0 \
    STORAGE_LOCAL_PATH=/data/files \
    EMBEDDING_MODEL_PATH=/model \
    DEMO__DOCUMENTS_PATH=/app/demo \
    DEMO__VECTORS_PATH=/app/vectors.json \
    JOB_RUNNER=thread \
    DB_POOL_SIZE=5 \
    EMBEDDING_BATCH_SIZE=8 \
    OMP_NUM_THREADS=1 \
    MALLOC_ARENA_MAX=2
USER postgres
# The database is created and migrated now, so that a cold start only has to open it.
RUN bash prepare.sh
ENTRYPOINT []
CMD ["bash", "start.sh"]
