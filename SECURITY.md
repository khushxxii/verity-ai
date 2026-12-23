# Security

## Reporting

Please report a vulnerability privately to the maintainers, through the repository's "Report a
vulnerability" button, and not in a public issue.

## What is defended

| Threat | Main defence | If that fails |
| --- | --- | --- |
| A user of organisation A reads data of B | Every query filters by the session's organisation | Row-level security in PostgreSQL |
| A member reads a restricted collection | Access is part of every document and search query | Second check on the final passages |
| A document tells the model to misbehave | The model only ever receives passages the asker may read, and has no tools | Output cleaning, citation checks, flags |
| A stolen database copy | Argon2id password hashes, only hashes of session and invitation tokens | Sessions expire |
| A hostile file | Type, size and archive limits, time limits, separate process without privileges | Failure is contained to one job |

## Controls

Numbers follow the project's security requirements. Test names are in `backend/tests/`.

1. **Tenant isolation.** The organisation comes from the server-side session. No endpoint takes it
   as a parameter. Tables with tenant data carry `organisation_id`, and composite foreign keys stop
   a row from pointing at another tenant's parent.
   *`test_isolation.py`*
2. **Roles.** Admins manage people, collections and settings. Editors manage documents where they
   have write access. Viewers read. The role is read from the database on each request, so a change
   applies at once. The last admin cannot be removed.
   *`test_organisations.py`*
3. **Server-side authorisation.** The rules are two SQL expressions in `auth/context.py`, used by
   every query. The interface hides what a role cannot do, but nothing depends on that. Unknown and
   forbidden ids both answer 404, so ids cannot be probed.
   *`test_every_route_needs_a_login` walks the whole API, so a new route cannot be forgotten.*
4. **File validation.** The type is decided from the bytes and must match the extension. DOCX
   archives are checked for unpacked size and entry count. File names are cleaned and never used as
   paths. Files download as attachments with `nosniff`; PDFs and text can open in the browser.
   *`test_documents.py`, `test_parsing.py`*
5. **Size limits.** 25 MB per file, counted while bytes arrive and not taken from a header. Also
   1,000 pages, 5 million characters, and 10 minutes of processing.
6. **Rate limits.** Sign-in (per address and per account), registration, questions, uploads and
   requests in total. Stored in Redis with hashed keys. If Redis is down, requests pass and an error
   is logged: a cache outage should not lock everyone out.
7. **Input validation.** Pydantic schemas with length limits on every body and parameter.
8. **SQL injection.** SQLAlchemy binds every value. Search text is turned into quoted lexemes by
   PostgreSQL before it is used in a query.
9. **Sessions.** 256-bit random tokens in an HttpOnly, SameSite=Lax cookie, Secure under HTTPS. They
   end after 12 idle hours or 7 days, on sign-out, and everywhere else on a password change. Writes
   with a foreign `Origin` are refused. A sign-in with an unknown email takes as long as one with a
   wrong password.
   *`test_auth.py`*
10. **Secrets** come from the environment. The API key is a `SecretStr` that no log or error prints,
    and the browser never receives it. Only the migration container knows the owner password.
11. **Cross-tenant retrieval.** Both searches filter inside SQL, before ranking. Naming a foreign
    collection in a request cannot widen the search.
    *`test_naming_a_foreign_collection_does_not_widen_the_search`*
12. **Prompt injection in uploads.** Passages go in the user message, between markers with a random
    value the author of a document cannot guess. Phrases that look like instructions are flagged for
    readers. The flag is a hint, not a barrier.
13. **Malicious instructions in retrieved text.** Assume the model obeys them. It has no tools and
    no access to anything beyond the passages in front of it, all of which the asker may read. Links,
    images and HTML are stripped from answers, which closes the usual way to send data out. The
    content security policy blocks foreign images and scripts too.
    *`test_prompt_injection.py` uses a model that obeys the attacker, and still nothing leaks.*
14. **Errors.** One JSON format with a safe message, a code and a request id. Unexpected errors are
    logged with their type and trace, and the caller sees only a general message. A provider's error
    text can quote the prompt, so it is neither shown nor logged.

**Logs** hold ids, counts and timings. Questions, answers, passages, file names and emails are never
logged, and a filter redacts those fields if a future change slips.

## The public demo

With `DEMO__ENABLED`, anyone can create a guest. A guest is the admin of a new organisation, so tenant
isolation keeps visitors apart. Registration and invitations are refused, questions and uploads have
daily allowances, and these fail closed: without Redis no question is answered. The clean-up deletes
only accounts under `@demo.invalid`, a domain the registration form cannot accept. With `PROXY_SECRET`,
the API answers only the web application. *`test_demo.py`*

In the single-container image, the database accepts only the restricted role, over a local socket and
without a password. Row-level security therefore still applies.

## Do the tests notice?

A security test that cannot fail is worthless, so each layer was removed in turn:

| Removed | Result |
| --- | --- |
| Collection filter in the search query | 2 tests fail |
| Tenant check in `match_chunks` | 1 test fails |
| Row-level security | 3 tests fail |

The isolation tests also run the search *without* row-level security, to show that the queries hold
on their own, and unfiltered queries *with* it, to show that the database does.

## Known limits

- Membership, invitation, session and user tables are not under row-level security, because signing
  in has to read them before a tenant is known. Their queries are few, in `repositories/identity.py`.
- Registering with a known email says that it is taken. Hiding that needs email confirmation, which
  needs an email service. Registration is rate limited, and `REGISTRATION_ENABLED=false` limits it
  to people with an invitation.
- There is no second factor and no single sign-on.
- Files are not scanned for malware. Verity never executes them, but people download them.
- With `EMBEDDING_PROVIDER=openai`, the full text of every document goes to OpenAI. With the default,
  only the passages used for a question do.
- Behind Next.js alone, all users share one address for the address-based limits. In production, let
  the load balancer send `/api` to the backend and set `TRUSTED_PROXY_HOPS=1`.
