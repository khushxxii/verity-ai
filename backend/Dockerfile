# One image for the API, the worker, the scheduler and the migrations. The command decides.
FROM python:3.12-slim-bookworm AS build
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# The embedding model is part of the image, so starting a container downloads nothing.
FROM build AS model
COPY docker/fetch_model.py ./
RUN .venv/bin/python fetch_model.py /model

FROM python:3.12-slim-bookworm
RUN useradd --uid 10001 --create-home verity && mkdir -p /data/files && chown verity /data/files
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY --from=model /model /model
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    STORAGE_LOCAL_PATH=/data/files \
    EMBEDDING_MODEL_PATH=/model \
    FASTEMBED_CACHE_PATH=/tmp/fastembed
USER verity
EXPOSE 8000
CMD ["uvicorn", "verity.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
