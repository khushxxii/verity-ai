# Architecture

## Overview

```mermaid
flowchart TB
    subgraph Browser
        UI[Next.js pages, React Query]
    end
    subgraph Web["Web container"]
        Next[Next.js server<br/>pages, CSP nonce, /api proxy]
    end
    subgraph Backend["Backend image, three processes"]
        API[API<br/>uvicorn, FastAPI]
        Worker[Worker<br/>Celery]
        Beat[Scheduler<br/>Celery beat]
    end
    DB[(PostgreSQL 17<br/>rows, vectors, full text, RLS)]
    Redis[(Redis<br/>queue, rate limits, embedding cache)]
    Store[(File storage<br/>disk or S3)]
    LLM[OpenAI, Groq or Ollama]

    UI -->|cookie, same origin| Next --> API
    API --> DB & Redis & Store
    API -->|question + permitted passages| LLM
    Beat -->|requeue stale jobs, delete sessions| Redis --> Worker
    Worker --> DB & Store
```

The browser sees one origin. That lets the session be an HttpOnly, SameSite cookie, with no token
that a script could read and no CORS configuration.

## Backend layout

`backend/src/verity/`. Dependencies point downwards, and nothing below `api` knows about HTTP.

| Package | Responsibility |
| --- | --- |
| `api` | Routes, schemas, error format, middleware, streaming |
| `auth` | Password hashing, tokens, `AccessContext` and the SQL that decides access |
| `services` | Business rules and transactions |
| `repositories` | Queries |
| `db` | Models, engine, tenant setting |
| `ingestion` | Validation, parsing, cleaning, chunking, injection flags, the indexing pipeline |
| `embeddings`, `llm`, `storage` | Interchangeable providers behind small protocols |
| `retrieval` | Permission-aware search, fusion, reranking |
| `rag` | The question pipeline. It receives a retriever and a generator, and yields events |
| `jobs` | Celery tasks and schedule |
| `evaluation` | Dataset, metrics, judges, report |

## Ingestion

```mermaid
stateDiagram-v2
    [*] --> Uploaded: stored, job queued
    Uploaded --> Processing: worker claims the job
    Processing --> Indexed: text, passages and vectors saved together
    Processing --> Uploaded: temporary fault, retried with backoff
    Processing --> Failed: unreadable file, or retries used up
    Indexed --> Uploaded: re-index
    Failed --> Uploaded: re-index
```

1. The API checks type, size and content, computes a SHA-256, stores the file under a generated
   key and queues a job.
2. The worker extracts text by page (PDF) or heading (DOCX, Markdown), and cleans it: repeated
   headers and footers, words hyphenated across lines, control characters.
3. The chunker splits at paragraphs, then sentences, then words. A passage never crosses a page
   and is an exact slice of the stored text, so a citation can be highlighted where it stands.
4. Embeddings are computed in batches. The new passages replace the old ones in one transaction,
   so a document stays searchable while it is re-indexed.

Jobs survive a crash. A task is acknowledged only when finished, a second delivery is harmless
because a document accepts only its current job, and the scheduler requeues work that stalled.

## Question pipeline

```mermaid
sequenceDiagram
    participant U as Browser
    participant P as RAG pipeline
    participant D as PostgreSQL
    participant M as Model
    U->>P: question
    P->>M: rewrite a follow-up to stand alone
    P->>P: embed the query (cached)
    P->>D: semantic search, permitted rows only
    P->>D: full-text search, permitted rows only
    P->>P: fuse (RRF), threshold, rerank
    P->>D: are the final passages still permitted?
    P-->>U: sources
    P->>M: rules + numbered passages + question
    M-->>U: answer, streamed
    P->>P: validate citations, find the supporting sentence
    P-->>U: stored answer with checked citations
```

If no passage passes the threshold, the pipeline says so and never calls the model. No database
connection is held while the model writes. When the reader presses Stop or closes the page, the
request to the model is cancelled.

**Citations.** The model only ever writes a number, such as `[2]`. Names, pages and links are looked
up from the database, so they cannot be invented. Unknown numbers are removed. For each valid one,
the sentence of the passage that best matches the statement is marked, and the share of the
statement's key terms found in the passage is stored as `support`.

**Transparency.** Under each answer, "How this answer was made" shows the query that was searched
for, the method, candidates and passages, timings, the model, tokens, and what was read but not
cited.

## Decisions

### Deviations from the requested stack

| Requested | Built | Reason |
| --- | --- | --- |
| Auth.js "or suitable" | Sessions in the FastAPI backend | Authorisation lives in Python. A second session system in Next.js would mean two sources of truth and a token to pass between them |
| Sentence Transformers | The same model, as ONNX through FastEmbed | Same vectors without PyTorch, which would add gigabytes to the image |
| OpenAI for answers | OpenAI, or a free open model through Ollama or Groq (`LLM_PROVIDER`) | Running costs. All three speak Chat Completions, so one client serves them and OpenAI stays available. Groq exists for hosts too small for a model. EVALUATION.md compares the answers |
| shadcn/ui | Components in its style, written by hand on the same Radix primitives | The registry was not reachable while building. The result is the same kind of code: owned by the project and accessible |

### Access is decided per collection

A document inherits access from its collection. Per-document lists give more control and are harder
to audit: nobody can say who reads what. A collection is open to the organisation or restricted to
admins and people with a grant.

### The filter is part of the search

Filtering after retrieval is simpler and wrong twice. Forbidden passages would take places in the
top 30, so permitted ones go missing, and any later bug would leak them. Both searches filter in
SQL. For vectors this uses pgvector's iterative scan, which keeps reading the index until enough
*permitted* neighbours are found.

### Row-level security, and what it costs

Every query filters by organisation, and PostgreSQL checks again. The application connects as a
role that does not own the tables, and each transaction starts by naming its tenant.

A load test showed the price. PostgreSQL does not let an operator that is not "leakproof" run
before a security policy, and full-text match is not. The full-text index was never used, and each
search read every passage of the organisation. The function `match_chunks` fixes this. It runs with
the owner's rights, uses the index and repeats the tenant check itself. Median time on 20,000
passages fell from 482 ms to 106 ms. A test proves that it returns nothing for another tenant.

### Hybrid search with a low full-text weight

Fusing both lists equally made ranking *worse* than vectors alone on the evaluation set, because
full-text search likes passages that share unimportant words. It is still what finds `HX-2214`. A
weight of 0.3 keeps exact codes on top and does less harm elsewhere, and reranking does the rest.
See [EVALUATION.md](EVALUATION.md).

### Losing access hides old answers

An answer built on a document can contain what the document says. When someone loses access, or the
document is deleted and they could not read its collection, their earlier answers from it are
hidden, and they are not sent to the model as history either.

### Synchronous database code

Routes run in FastAPI's thread pool with ordinary SQLAlchemy sessions, shared with the worker and
the evaluation. The slow part is the model, and it holds no connection. Async would add a second
way of doing everything for little gain at this scale.

## Performance

`backend/scripts/benchmark_retrieval.py`, 20,000 passages, 30 results per search, all under
row-level security, on a 4-core cloud container shared with the database:

| Search | Median | 95th percentile | Recall of the vector index |
| --- | --- | --- | --- |
| By meaning, all documents | 16 ms | 23 ms | 100% |
| By meaning, 1 in 50 documents permitted | 17 ms | 22 ms | 100% |
| By words, all documents | 106 ms | 123 ms | |
| By words, 1 in 50 documents permitted | 90 ms | 110 ms | |

The vectors are synthetic clusters, which are easier to index than real text, so read the recall as
an upper bound. Six random words match about one passage in six here, which is more than most real
questions do, and full-text time grows with that number. Embedding the question and the sentence
reranker come on top: about 0.3 s together on the same machine.

## Scaling

- API and web containers hold no state. Add more behind a load balancer.
- Workers scale by queue length. One document is one job.
- The scheduler must run once. A second one would only queue duplicate work that is then ignored.
- PostgreSQL is the limit. Past some millions of passages, partition `chunks` by organisation,
  which also keeps the vector index of one tenant from slowing another.
