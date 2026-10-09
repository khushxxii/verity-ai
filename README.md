# Verity AI

*Your organisation's knowledge, intelligently connected.*

**[Try the live demo](https://verity-ai-demo.netlify.app)**, no account needed. The first visit after a quiet spell takes
about a minute, while the free server wakes up.

Verity is a knowledge assistant for organisations. People upload documents, ask questions in plain
language, and get answers in which every statement links to the passage it came from. Someone who
may not read a document never gets an answer built on it.

![An answer with its source open next to it](docs/images/answer.png)

## What it does

- **Cited answers.** Each citation opens the exact passage with the supporting words marked, and
  links to the page in the original file. Citations are checked by code: a number that matches no
  retrieved passage is removed, and a citation that shares few words with its passage is flagged.
- **Hybrid search.** Vector similarity and PostgreSQL full-text search, combined with Reciprocal
  Rank Fusion, then reranked. Every stage is configurable and [measured](EVALUATION.md).
- **Real access control.** Organisations are isolated twice, by the queries and by row-level
  security in the database. Inside an organisation, collections can be limited to chosen people.
- **Documents.** PDF, DOCX, TXT and Markdown are validated, parsed and indexed in the background,
  with visible status, clear errors, duplicate detection, re-indexing and deletion.
- **Conversations** with streaming answers, follow-up questions, search, renaming and deletion.
- **Analytics** for admins: questions, latency by stage, tokens, estimated cost, failures.

<table><tr>
<td><img src="docs/images/documents.png" alt="Document library"></td>
<td><img src="docs/images/analytics.png" alt="Analytics"></td>
</tr></table>

## Quick start

You need [Docker](https://docs.docker.com/get-docker/) with Compose 2.24 or later, about 4 GB of
free memory, and port 3000.

```bash
cp .env.example .env      # then set OPENAI_API_KEY in it, or choose a free model, see below
docker compose up --build
```

Open <http://localhost:3000>, create an account and an organisation, and upload something. The
documents in [`backend/evaluation/corpus`](backend/evaluation/corpus) are a good start.

### Free models

Verity does not depend on OpenAI. Embeddings already run locally, and the answers can come from an open
model too.

**On your own machine, with [Ollama](https://ollama.com/download).** Nothing leaves the machine and there
is no limit. Install Ollama, then:

```bash
ollama pull qwen3.5:4b                                      # about 3.4 GB
ollama create verity-qwen3.5 -f infra/ollama/Modelfile      # the same model with room for the passages
```

With 16 GB of memory, use `qwen3.5:9b` in both places. It answered better in the [evaluation](EVALUATION.md).

Set `LLM_PROVIDER=ollama` in `.env`, remove `LLM_MODEL` and the two price lines if they are there, and
run `docker compose up -d`. On Linux, also set `OLLAMA_BASE_URL` to an address where the containers
reach Ollama.

**On Groq's servers.** For a host too small to run a model, such as the [demo](docs/DEMO.md). Create a key
at <https://console.groq.com/keys>, then set `LLM_PROVIDER=groq` and `GROQ_API_KEY`.

**No model at all.** Set `LLM_PROVIDER=extractive`. Verity then quotes the best sentences instead of writing an answer. This is a labelled development mode, and production refuses it. With
neither, the assistant says that the key is missing and everything else works.

Embeddings are computed locally by default, so documents leave your machine only as the few
passages sent to the model with a question.

## How it works

```mermaid
flowchart LR
    Browser -->|one origin| Web[Next.js]
    Web -->|/api| API[FastAPI]
    API --> DB[(PostgreSQL<br/>pgvector + full text)]
    API --> Redis[(Redis)]
    API --> Files[(Files<br/>disk or S3)]
    API -->|permitted passages only| LLM[OpenAI, Groq or Ollama]
    Redis -->|jobs| Worker[Celery worker]
    Worker --> Files
    Worker -->|text, passages, vectors| DB
```

[ARCHITECTURE.md](ARCHITECTURE.md) explains the pipeline and the decisions behind it.

| Part | Choice | Why |
| --- | --- | --- |
| Web | Next.js 16, TypeScript, Tailwind, Radix primitives, React Query | Accessible primitives with an own visual design |
| API | FastAPI, Pydantic, SQLAlchemy, Alembic | Typed from request to query |
| Search | PostgreSQL 17 with pgvector and full text | Permissions, vectors and text are filtered in one query |
| Jobs | Celery with Redis | Retries, time limits and crash recovery for hostile files |
| Models | OpenAI, Groq or Ollama for answers, MiniLM (ONNX, local) or OpenAI for embeddings | Local embeddings need no key and no PyTorch |

## Configuration

Compose reads `.env`. The ones that matter first:

| Variable | Default | Meaning |
| --- | --- | --- |
| `LLM_PROVIDER` | `openai` | Who writes answers: `openai`, `ollama`, `groq` or `extractive` |
| `LLM_MODEL` | depends on the provider | Its model |
| `OPENAI_API_KEY`, `GROQ_API_KEY` | none | The key of the chosen provider. Ollama needs none |
| `OLLAMA_BASE_URL` | Ollama on the host | Where Ollama listens |
| `OPENAI_BASE_URL` | OpenAI | Another server that speaks Chat Completions |
| `POSTGRES_PASSWORD`, `APP_DB_PASSWORD` | local values | Owner and application database roles |
| `PUBLIC_ORIGIN` | `http://localhost:3000` | The address in the browser. Other origins are refused |
| `EMBEDDING_PROVIDER` | `local` | `local` or `openai` |
| `STORAGE_BACKEND`, `S3_BUCKET` | `local` | Where files are kept |
| `CHUNKING__CHUNK_SIZE`, `CHUNKING__CHUNK_OVERLAP` | 200, 40 | Passage size, in tokens |
| `RAG__TOP_K` | 6 | Passages given to the model |
| `RAG__SIMILARITY_THRESHOLD` | 0.25 | Below this, a passage does not count as evidence |
| `RAG__SEMANTIC_WEIGHT`, `RAG__LEXICAL_WEIGHT` | 1.0, 0.3 | Weights in the fusion |
| `RAG__RERANKER` | `sentence` | `none`, `sentence` or `cross_encoder` |
| `RAG__MAX_CONTEXT_TOKENS` | 2400 | Upper limit for all passages together |

[`backend/src/verity/config.py`](backend/src/verity/config.py) lists every setting with its limits.

## Database

Compose starts PostgreSQL with pgvector, creates a restricted role for the application, and runs
the migrations before the API starts. To run them by hand:

```bash
docker compose run --rm migrate                          # upgrade to the newest version
docker compose run --rm migrate alembic downgrade -1     # undo the last one
docker compose run --rm migrate alembic history
```

The tables are described in [docs/DATABASE.md](docs/DATABASE.md).

## Tests

[CONTRIBUTING.md](CONTRIBUTING.md) sets up a development environment without containers. Then:

```bash
cd backend  && uv run pytest -n auto      # real PostgreSQL and Redis, scripted model
cd frontend && npm test                   # components and flows
cd frontend && npm run e2e                # a browser against the running application
```

The end-to-end test registers, creates an organisation, uploads a PDF, waits for the index, asks,
checks the cited passage, and then proves that a user of another organisation cannot reach any of
it. It expects `LLM_PROVIDER=extractive`, so that its result does not depend on a model.

One test calls the real API, and costs a fraction of a cent:

```bash
RUN_LIVE_OPENAI=1 OPENAI_API_KEY=... uv run pytest tests/test_providers.py -k live
```

## Evaluation

```bash
cd backend
uv run verity-eval                                             # retrieval, no key needed
LLM_PROVIDER=openai OPENAI_API_KEY=... uv run verity-eval --judge model   # written answers too
```

On the included set of 80 questions, reranked hybrid search puts a right passage first for 92% of
answerable questions, against 82% for vector search alone and 47% for full-text search alone.
[EVALUATION.md](EVALUATION.md) has the method, the results that did not go as planned, and the
limits of a set this small.

## Deployment

`compose.prod.yml` runs everything on one server with automatic TLS.
[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) covers that and an AWS architecture with ECS Fargate, RDS,
ElastiCache and S3.

## Documentation

| | |
| --- | --- |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, pipeline, decisions and deviations |
| [SECURITY.md](SECURITY.md) | Threats, controls and the tests that prove them |
| [EVALUATION.md](EVALUATION.md) | Method, results, limits |
| [docs/API.md](docs/API.md) | Endpoints, errors, the answer stream |
| [docs/DATABASE.md](docs/DATABASE.md) | Schema and row-level security |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Single server and AWS |
| [docs/DEMO.md](docs/DEMO.md) | A free public demo on Netlify and Render |
| [docs/BUILD_LOG.md](docs/BUILD_LOG.md) | What each phase delivered and left open |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development setup and conventions |

## Known limits

- The automated tests use a scripted client and a local server that speaks the OpenAI protocol. OpenAI
  and Groq with real keys were checked by hand, not in CI.
- Scanned PDFs without a text layer fail with a clear message. There is no OCR.
- Full-text search uses English word forms, and the default embedding model is mainly English.
- Invitations are links that an admin sends. Verity sends no email, so there is also no password
  reset by email.
- The interface has a light theme only.
