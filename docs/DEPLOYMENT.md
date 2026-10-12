# Deployment

## What production needs

| Setting | Value |
| --- | --- |
| `ENVIRONMENT` | `production`. Hides the API reference, refuses quote mode and a plain-HTTP origin |
| `PUBLIC_ORIGIN` | `https://…`, exactly as in the browser |
| `TRUSTED_PROXY_HOPS` | `1` behind one proxy that sets `X-Forwarded-For`, otherwise rate limits see the proxy |
| `OPENAI_API_KEY` or `GROQ_API_KEY` | From a secret store. `LLM_PROVIDER` decides which is needed |
| `DATABASE_URL` | The `verity_app` role |
| `MIGRATION_DATABASE_URL` | The owner, for the migration task only |

The application starts only if these are consistent.

For a free public demo on Netlify and Render, see [DEMO.md](DEMO.md).

## One server

Point a DNS record at the server and open ports 80 and 443. In `.env`, set strong passwords, the API
key and `DOMAIN=verity.example.com`. Then:

```bash
docker compose -f docker-compose.yml -f compose.prod.yml up --build --detach --wait
```

Caddy obtains the certificate and sends `/api` straight to the backend. Back up two volumes:

```bash
docker compose exec -T db pg_dump -U verity -Fc verity > verity.dump
docker run --rm -v verity_files:/files:ro -v "$PWD:/backup" alpine tar czf /backup/files.tgz -C /files .
```

## AWS

This is a design, not a tested template. The images, the S3 storage and a database owner without
superuser rights, as RDS has, are tested. The AWS resources themselves have not been created.

```mermaid
flowchart TB
    User --> R53[Route 53] --> ALB[Application Load Balancer<br/>TLS from ACM, AWS WAF]
    subgraph VPC
        subgraph Private["Private subnets, two zones"]
            Web[ECS Fargate: web]
            API[ECS Fargate: api]
            Worker[ECS Fargate: worker]
            Beat[ECS Fargate: scheduler, one task]
            RDS[(RDS PostgreSQL 17<br/>Multi-AZ)]
            EC[(ElastiCache)]
        end
        NAT[NAT gateway]
    end
    ALB -->|/api/*| API
    ALB -->|everything else| Web
    API & Worker & Beat --> RDS & EC
    API & Worker -->|gateway endpoint| S3[(S3)]
    API --> NAT --> OpenAI
    SM[Secrets Manager] -.-> API & Worker & Beat
    API & Worker & Web & Beat -.-> CW[CloudWatch Logs]
```

| Need | Service | Notes |
| --- | --- | --- |
| Containers | ECS on Fargate | API and worker: 1 vCPU, 2 GB. Web and scheduler: 0.25 vCPU, 0.5 GB |
| Database | RDS for PostgreSQL 17 | [Supports pgvector 0.8](https://aws.amazon.com/about-aws/whats-new/2024/11/amazon-rds-for-postgresql-pgvector-080). Encrypted, automated backups |
| Queue, limits | ElastiCache, Redis OSS 7 or Valkey | Cluster mode off, which Celery needs. `maxmemory-policy noeviction` |
| Files | S3 | Block public access, encryption, versioning. `STORAGE_BACKEND=s3` |
| Secrets | Secrets Manager | Referenced in the task definitions, never in the image |
| Images | ECR, or GHCR from the release workflow | |

### Steps

1. **Network.** A VPC with two zones. Security groups: load balancer to web and API, those and the
   worker to database and cache, nothing else inbound.
2. **Data.** Create RDS, ElastiCache and the bucket. Create the application role once, from inside the
   VPC, with a `psql` client:
   ```bash
   PGHOST=… PGPASSWORD=… POSTGRES_USER=<master user> POSTGRES_DB=verity \
     APP_DB_PASSWORD=… bash infra/postgres/01-app-role.sh
   ```
   The migration creates the `vector` extension, which the RDS master user may do.
3. **Permissions.** A task role for API and worker with `s3:GetObject`, `s3:PutObject` and
   `s3:DeleteObject` on the bucket's objects, and `s3:ListBucket` on the bucket. Without the last one,
   S3 reports a missing file as "access denied". No access keys anywhere.
4. **Images.** Push a tag such as `v1.0.0`. The release workflow builds both images with an SBOM and
   provenance.
5. **Migrate.** Run the backend image as a one-off task with `alembic upgrade head` and
   `MIGRATION_DATABASE_URL`. Do this before each rollout. Keep migrations compatible with the running
   version: add first, remove a release later.
6. **Services.** One backend image, three commands (see `docker-compose.yml`). Health check of the API:
   `/api/health/ready`. Of the web service: `/icon.svg`. Keep exactly one scheduler.
7. **Load balancer.** Route `/api/*` to the API and the rest to web. Set the idle timeout to 120
   seconds, because a model may think for a while before its first word. Set `TRUSTED_PROXY_HOPS=1`.
   AWS WAF inspects only the start of large bodies, so allow uploads on `/api/v1/documents`.

### Operating it

- **Scale** the API by requests per target, and workers by queue length: publish `LLEN celery` as a
  metric.
- **Alert** on 5xx responses, on the log events `llm_request_failed`, `rate_limit_unavailable` and
  `ingestion_failed`, on database storage and on queue age.
- **Roll back** by deploying the previous image. Undo a migration only if it is the cause.
- **Restore** is worth rehearsing: a database snapshot and the bucket's versions together. A file
  without a row is harmless, and a row without its file shows a clear error.
- **Cost** is dominated by RDS Multi-AZ, NAT and the model. A single-zone database and one task per
  service are enough for a trial.
