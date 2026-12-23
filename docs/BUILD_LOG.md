# Build log

What each phase delivered, how it was checked and what it left open.

## 1. Architecture and foundation

Repository layout, configuration, PostgreSQL with pgvector, Redis, the restricted database role.
*Files:* `backend/pyproject.toml`, `src/verity/{config,logs,errors}.py`, `db/`, `infra/postgres/`.
*Decision:* sessions in the backend instead of Auth.js. See [ARCHITECTURE.md](../ARCHITECTURE.md).

## 2. Backend foundations

Accounts, organisations, roles, invitations, collections with grants, document API, row-level security.
*Files:* `auth/`, `services/`, `repositories/`, `api/`, `migrations/versions/0001_initial_schema.py`.
*Checked:* migrations apply, revert and match the models. Tests of sign-in, sessions and roles.

## 3. Ingestion

Validation, parsers, cleaning, two chunking strategies, embeddings, Celery worker with retries.
*Files:* `ingestion/`, `embeddings/`, `storage/`, `jobs/`.
*Checked:* damaged, encrypted, empty and disguised files, retries, duplicates, crash recovery.
*Open:* no OCR.

## 4. RAG engine

Permission-aware hybrid search, fusion, two rerankers, context assembly, answers, citation checks.
*Files:* `retrieval/`, `rag/`, `llm/`, `services/conversations.py`.
*Checked:* each stage alone and through the API.
*Open:* never run against the real OpenAI API, because no key was available.

## 5. Frontend

All pages, streaming chat, source panel, analytics, settings.
*Files:* `frontend/src/`.
*Checked:* component and flow tests, two browser tests, and every page by eye on desktop and phone.
*Found by this:* no way back from a failed confirmation, a dashboard wider than a phone.

## 6. Security and evaluation

Isolation, permission and injection tests, dataset, metrics, report, load test.
*Files:* `tests/test_isolation.py`, `tests/test_prompt_injection.py`, `evaluation/`,
`scripts/benchmark_retrieval.py`, `migrations/versions/0002_match_chunks.py`.
*Checked:* protections removed one at a time, to see the tests fail.
*Found by this:* equal fusion weights make search worse. Row-level security disabled the full-text
index, which `0002` repairs.
*Open:* faithfulness of a real model is not measured yet.

## 7. Deployment

Images, Compose for development and production, CI and release workflows, AWS design.
*Files:* `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `compose.*.yml`,
`.github/workflows/`, `docs/DEPLOYMENT.md`.
*Checked:* the browser tests against the Compose stack, and the production stack over TLS with a
stand-in for the model server.
*Found by this:* pressing Stop ended the answer on screen but not the request to the model.
*Open:* the workflows have not run on GitHub, and nothing has been deployed to AWS.
