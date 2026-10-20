# Public demo, free of charge

A version anyone can open from a link, on a `netlify.app` address. Visitors need no account. Each gets
a private workspace with 14 sample documents, as its admin, so every feature can be tried.

```mermaid
flowchart LR
    Visitor --> Netlify[Netlify: pages and /api forwarding]
    Netlify -->|x-proxy-secret| Render[Render, one container:<br/>API, jobs, PostgreSQL, Redis]
    Render --> OpenAI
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

## What protects your money

| Limit | Default | Setting |
| --- | --- | --- |
| Questions, everyone together | 100 a day | `DEMO__QUESTIONS_PER_DAY` |
| Questions per address | 20 a day | `DEMO__QUESTIONS_PER_ADDRESS_PER_DAY` |
| Uploads and re-indexing per guest | 5 a day | `DEMO__UPLOADS_PER_DAY` |
| File size and length | 2 MB, 60 pages | `MAX_UPLOAD_BYTES`, `MAX_DOCUMENT_PAGES` |
| New guests | 10 an hour per address, 300 a day | `DEMO__GUESTS_…` |

The counters live in the container, so a restart resets them. The limit that always holds is the one at
OpenAI: use a separate project with a [hard spending limit](https://developers.openai.com/api/docs/guides/spend-limits).
When it is reached, the assistant says so and the rest of the demo keeps working.

Registration and invitations are off. Workspaces are deleted after 24 hours at the latest while the
container runs. The backend refuses requests that do not come through the Netlify site.

### With a free model instead of OpenAI

Render's free plan is too small to run a model, so Ollama does not fit here. Groq runs open models on its
own servers. In Render's environment variables, set `LLM_PROVIDER=groq` and `GROQ_API_KEY`, and
`DEMO__QUESTIONS_PER_DAY=50`. Remove `LLM_MODEL` if it is set.

[Groq's published limits](https://console.groq.com/docs/rate-limits) for `gpt-oss-120b` were 100 requests
and 200,000 tokens a day, 10 requests and 8,000 tokens a minute, on 2026-12-31. A follow-up question
takes two requests. That is why the daily limit above is 50 rather than 100. The page does not say
clearly whether these are the limits of the free plan, so check
[your account's](https://console.groq.com/settings/limits). When a limit is reached, the assistant asks
the visitor to try again later.

This setup has not been tried against Groq yet.

## Setting it up

1. **OpenAI.** Create a project for the demo. Under its Limits, set a monthly spend limit such as
   5 dollars and turn on *Enforce a hard limit*. Create a key in that project.
2. **Netlify.** Import this repository, choose the branch, and pick the site name, which becomes
   `https://<name>.netlify.app`. The build settings come from `netlify.toml`.
3. **Render.** Create a Blueprint from this repository and branch. It asks for `OPENAI_API_KEY` and for
   `PUBLIC_ORIGIN`, which is the Netlify address with `https://` and without a slash at the end.
4. **Connect them.** In Netlify's environment variables, set `BACKEND_URL` to the address of the Render
   service and `PROXY_SECRET` to the value Render generated under that name. Deploy the site again.

To take the demo down, delete or suspend both services.
