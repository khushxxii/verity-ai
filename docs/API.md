# API

Base path `/api/v1`. While the application runs outside production, the interactive reference is at
<http://localhost:3000/api/docs>, generated from the code. This page explains what it does not.

## Conventions

- **Authentication** is the `verity_session` cookie, set by registering or signing in.
- **The organisation** comes from the session. Switch with `POST /organisations/{id}/switch`.
- **Browsers** must call from `PUBLIC_ORIGIN`. Writes from other origins get 403.
- **Lists** return `{"items": [...], "total": n}` and take `limit` and `offset`.

Errors always look like this. `X-Request-ID` in the response headers finds the log entry.

```json
{"error": {"code": "duplicate_document", "message": "…", "details": {"document_id": "…"}}}
```

| Status | Codes |
| --- | --- |
| 401 | `not_authenticated`, `bad_credentials` |
| 403 | `permission_denied`, `no_organisation`, `cross_site_request` |
| 404 | `not_found`, also for things you may not see |
| 409 | `conflict`, `duplicate_document`, `email_taken`, `name_taken`, `last_admin`, `collection_not_empty`, `already_member` |
| 413 | `file_too_large` |
| 422 | `invalid_input` with `details.fields`, `unsupported_file_type`, `content_mismatch`, `empty_file` |
| 429 | `rate_limited`, with a `Retry-After` header |
| 502, 503 | `backend_unreachable`, `service_unavailable` |

## Endpoints

| Method and path | Role | |
| --- | --- | --- |
| `POST /auth/register`, `/auth/login`, `/auth/logout` | | |
| `GET /auth/me` | any | User, organisation, role, assistant status |
| `POST /auth/password` | any | Signs out other sessions |
| `POST /organisations` | any | Create one and become its admin |
| `POST /organisations/{id}/switch` | member | |
| `PATCH /organisation` | admin | Rename |
| `GET /members`, `PATCH`/`DELETE /members/{user_id}` | admin | |
| `GET`/`POST /invitations`, `DELETE /invitations/{id}` | admin | The link is returned once |
| `POST /invitations/preview`, `/invitations/accept` | | With the token from the link |
| `GET /collections` | any | Readable ones |
| `POST /collections`, `PATCH`/`DELETE /collections/{id}` | admin | |
| `GET /collections/{id}/grants`, `PUT`/`DELETE …/grants/{user_id}` | admin | |
| `GET /documents` | any | `q`, `status`, `collection_id`, `file_type`, `sort` |
| `POST /documents` | editor | Multipart: `file`, `collection_id`. Answers 202 |
| `GET /documents/{id}`, `…/content`, `…/file?inline=true` | any | |
| `PATCH`/`DELETE /documents/{id}`, `POST …/reindex` | editor | |
| `POST /ask` | any | Streams, see below |
| `POST /search` | any | Passages without an answer |
| `GET /suggested-questions` | any | |
| `GET /conversations`, `GET`/`PATCH`/`DELETE /conversations/{id}` | any | Only your own |
| `GET /dashboard` | any | |
| `GET /analytics?days=30` | admin | |
| `GET /api/health/live`, `/api/health/ready` | | Outside `/api/v1` |

"Editor" and "any" always mean *in collections this person can reach*.

## The answer stream

`POST /ask` with `question`, and optionally `conversation_id` and `collection_ids`. The answer is
`text/event-stream`, one JSON object per event:

| `type` | Fields | |
| --- | --- | --- |
| `started` | `conversation_id`, `title` | First |
| `sources` | `sources` | Passages the model will read |
| `delta` | `text` | Repeated |
| `finished` | `message` | The stored answer. Citations are validated now, so replace the streamed text with it |
| `failed` | `message` | Instead of `finished` |

Errors before the stream starts are ordinary JSON errors. Closing the connection stops the model.

```bash
api=http://localhost:3000/api/v1
curl -s -c jar "$api/auth/login" -H 'Content-Type: application/json' \
  -d '{"email": "you@example.com", "password": "…"}'
curl -N -b jar "$api/ask" -H 'Content-Type: application/json' \
  -d '{"question": "How many days of leave do I get?"}'
```
