# Contributing

## Development setup

You need Docker, [uv](https://docs.astral.sh/uv/) and Node.js 22 or later.

```bash
cp .env.example .env
docker compose -f docker-compose.yml -f compose.dev.yml up -d db redis

cd backend
cat > .env <<'EOF'
DATABASE_URL=postgresql+psycopg://verity_app:local-app-password@localhost:5432/verity
MIGRATION_DATABASE_URL=postgresql+psycopg://verity:local-owner-password@localhost:5432/verity
LLM_PROVIDER=extractive
LOG_JSON=false
EOF
uv sync
uv run alembic upgrade head
```

Then, in three terminals:

```bash
cd backend  && uv run uvicorn verity.main:app --reload
cd backend  && uv run celery -A verity.jobs.celery_app worker --beat -s /tmp/verity-beat
cd frontend && npm install && npm run dev
```

The first question or upload downloads the embedding model, about 90 MB, from Hugging Face.

## Checks

CI runs all of these.

```bash
cd backend
uv run ruff check . && uv run ruff format --check . && uv run mypy
export TEST_DATABASE_OWNER=verity:local-owner-password TEST_DATABASE_APP=verity_app:local-app-password
uv run pytest -n auto            # makes its own databases, verity_test_*

cd ../frontend
npm run lint && npm run format:check && npm run typecheck && npm test
npx playwright install chromium && npm run e2e      # needs the application running
```

`E2E_BASE_URL` points the browser tests at another address, `E2E_CHROMIUM_PATH` at another browser.

## Conventions

- **Access rules live in `auth/context.py`.** A query on documents or passages uses
  `readable_collections` or `writable_collections`. If you add a route, `test_isolation.py` picks it up
  for the login check. Add a cross-tenant test for whatever it returns.
- **Routes stay thin.** They parse, call a service and shape the result. The RAG pipeline knows nothing
  about HTTP.
- **No document text, questions or emails in logs.**
- **Numbers in the docs come from a run.** After changing search, chunking or prompts, run
  `uv run verity-eval` and commit the report. After changing search queries, run
  `uv run python scripts/benchmark_retrieval.py`.
- **Tests use real PostgreSQL and Redis.** Only models are faked.
- **The interface uses two colours with meaning.** Green is the application, yellow marks evidence
  and nothing else.
- Comments explain why. British spelling.
