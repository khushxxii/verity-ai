# Database

PostgreSQL 17 with pgvector 0.8 or later. The schema is defined in
[`models.py`](../backend/src/verity/db/models.py) and created by the Alembic migrations in
`backend/migrations/versions/`. CI checks that the two agree.

```mermaid
erDiagram
    users ||--o{ memberships : has
    organisations ||--o{ memberships : has
    users ||--o{ user_sessions : "is signed in with"
    organisations ||--o{ invitations : sends
    organisations ||--o{ collections : owns
    collections ||--o{ collection_grants : "is opened by"
    memberships ||--o{ collection_grants : receives
    collections ||--o{ documents : holds
    documents ||--o{ document_sections : "has text in"
    documents ||--o{ chunks : "is indexed as"
    documents ||--o{ ingestion_jobs : "is processed by"
    users ||--o{ conversations : owns
    conversations ||--o{ messages : contains
    messages ||--o{ message_sources : "is based on"
    chunks |o--o{ message_sources : "is cited by"
    organisations ||--o{ query_metrics : measures
```

| Table | Purpose |
| --- | --- |
| `users` | People. Email in lower case, Argon2id hash |
| `organisations` | Tenants |
| `memberships` | Who belongs where, and the role: `admin`, `editor`, `viewer` |
| `user_sessions` | SHA-256 of the session token, current organisation, expiry |
| `invitations` | SHA-256 of the one-time token, email, role, expiry |
| `collections` | Name and visibility: `organisation` or `restricted` |
| `collection_grants` | `read` or `write` for one member on one collection |
| `documents` | File metadata, status, error, storage key, content hash, current job |
| `document_sections` | Extracted text, one row per page or heading |
| `chunks` | Passages with position in their section, vector and search vector |
| `ingestion_jobs` | One row per indexing run, for retries and analytics |
| `conversations`, `messages` | Private to one user. Answers keep a trace of how they were made |
| `message_sources` | Passages an answer was given, which were cited, and where the evidence is |
| `query_metrics` | Timings, tokens and cost per question, without its text |

## Indexes that matter

| Index | Serves |
| --- | --- |
| `ix_chunks_embedding`, HNSW with cosine distance | Search by meaning |
| `ix_chunks_search_vector`, GIN | Search by words. `search_vector` is generated from heading and text |
| Unique content hash per collection | Duplicate detection, also when two uploads race |
| Organisation and date on documents, jobs and metrics | Lists and analytics |

Vectors have 384 dimensions. `text-embedding-3-small` is asked for the same number, so both
providers fit one column. `embedding_model` is stored with every passage and searches read only the
current one, so vectors of two models are never compared. After changing the model, re-index.

## Roles and row-level security

| Role | Used by | Rights |
| --- | --- | --- |
| `verity`, the owner | Migrations | Everything |
| `verity_app` | API, worker, scheduler | Read and write rows. No DDL, no bypass of policies |

These tables have a policy that compares `organisation_id` with the transaction's tenant:
`collections`, `collection_grants`, `documents`, `document_sections`, `chunks`, `ingestion_jobs`,
`conversations`, `messages`, `message_sources`, `query_metrics`.

```sql
USING (organisation_id = NULLIF(current_setting('app.current_organisation', true), '')::uuid)
```

The setting is made at the start of each transaction and ends with it, so a pooled connection cannot
carry it into another request. Without it, the tables look empty. To look at data by hand:

```sql
BEGIN;
SELECT set_config('app.current_organisation', '<organisation id>', true);
SELECT title, status FROM documents;
COMMIT;
```

`match_chunks` is the one function with the owner's rights. [ARCHITECTURE.md](../ARCHITECTURE.md)
explains why it exists.

## Migrations

```bash
cd backend
uv run alembic revision --autogenerate -m "add something"   # then read and edit the file
uv run alembic upgrade head
uv run alembic check                                        # do models and migrations agree?
```

A new table with tenant data needs `organisation_id`, a policy and an entry in `TENANT_TABLES`. A
test fails if the policy is missing.
