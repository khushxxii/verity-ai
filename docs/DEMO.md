# Public demo, free of charge

A version anyone can open from a link, on a `netlify.app` address. Visitors need no account. Each gets
a private workspace with 14 sample documents, as its admin, so every feature can be tried.

```mermaid
flowchart LR
    Visitor --> Netlify[Netlify: pages and /api forwarding]
    Netlify -->|x-proxy-secret| Render[Render, one container:<br/>API, jobs, PostgreSQL, Redis]
    Render --> Groq
```

Netlify runs JavaScript, TypeScript and Go, but not Python, PostgreSQL or a background worker. Those run
in one container on Render's free plan (`infra/render`, `render.yaml`). This is a demo setup: nothing in
the container is kept. For real data, see [DEPLOYMENT.md](DEPLOYMENT.md).

## What a visitor notices

Render stops the container after 15 minutes without visitors and starts it on the next visit. The page
says so while they wait. Under Render's limits (0.1 CPU, 512 MB), reproduced locally with Docker:

| Step | Time |
| --- | --- |
| Starting the container, without what Render itself adds (it says about a minute) | 16 to 22 s |
| Opening a workspace | 7 to 9 s |
| Finding passages, first question | 4 to 9 s |
| Finding passages, later questions | 2 to 3 s |
| Memory in use | about 300 MB |

A stop also deletes every workspace, so a visitor who returns later starts a new one. Render's paid
plan for a small always-on service removes the wait.

## Limits for visitors

| Limit | Default | Setting |
| --- | --- | --- |
| Questions, everyone together | 100 a day | `DEMO__QUESTIONS_PER_DAY` |
| Questions per address | 20 a day | `DEMO__QUESTIONS_PER_ADDRESS_PER_DAY` |
| Uploads and re-indexing per guest | 5 a day | `DEMO__UPLOADS_PER_DAY` |
| File size and length | 2 MB, 60 pages | `MAX_UPLOAD_BYTES`, `MAX_DOCUMENT_PAGES` |
| New guests | 10 an hour per address, 300 a day | `DEMO__GUESTS_…` |

The counters live in the container, so a restart resets them. The limits at the providers always hold.

Registration and invitations are off. Workspaces are deleted after 24 hours at the latest while the
container runs. The backend refuses requests that do not come through the Netlify site.

### The model

Render's free plan is too small to run a model, so Ollama does not fit here. Groq runs open models on its
own servers, without a payment card. Its [limits](https://console.groq.com/docs/rate-limits), as of
2026-12-31, are 100 requests and 200,000 tokens a day and 8,000 tokens a minute for each model. A question
takes one request and about 2,000 tokens, more with earlier turns, and a follow-up two requests. That
makes about four questions a minute.
`gpt-oss-120b` answers first and `gpt-oss-20b` takes over when it is at its limit. Together they cover the
100 questions a day above, unless most are follow-ups. The smaller model cites less reliably, see
[EVALUATION.md](../EVALUATION.md). If both are at their limit, the assistant says so and the rest keeps working.

With `LLM_PROVIDER=openai` and `OPENAI_API_KEY` it uses OpenAI instead. Then set a
[hard spending limit](https://developers.openai.com/api/docs/guides/spend-limits) on a project of its own.

## What it costs

Nothing, as long as no payment method is added to these accounts:

| Part | Plan | When it runs out |
| --- | --- | --- |
| Pages | Netlify Free, a fixed amount of credits a month. Each deploy takes 15 | The site pauses until next month |
| API, jobs, database, Redis | Render Free, 750 hours a month | The service pauses until next month |
| Embeddings | Run inside the container | No limit |
| Answers | Groq, no card | Answers pause, the rest works |

## Setting it up

1. **Groq.** Create a key at <https://console.groq.com/keys>. No payment card is needed.
2. **Netlify.** Import this repository, choose the branch, and pick the site name, which becomes
   `https://<name>.netlify.app`. The build settings come from `netlify.toml`.
3. **Render.** Create a Blueprint from this repository and branch. It asks for `GROQ_API_KEY` and for
   `PUBLIC_ORIGIN`, which is the Netlify address with `https://` and without a slash at the end.
4. **Connect them.** In Netlify's environment variables, set `BACKEND_URL` to the address of the Render
   service and `PROXY_SECRET` to the value Render generated under that name. Deploy the site again.

To take the demo down, delete or suspend both services.
