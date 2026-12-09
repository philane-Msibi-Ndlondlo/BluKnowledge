# Phase 4.3 — Background processing and private document storage

## Operational status

Phase 4.3 is implemented and accepted for local development. It is not production-ready until a private Cloudflare R2 bucket, least-privilege credentials, production Redis, monitoring, backups, and deployment-specific secrets are configured and verified. No live R2 bucket or paid inference call was used during implementation.

## Architecture

The upload request performs only bounded work: authenticate, validate the file, enforce size/type/content rules, calculate SHA-256, store the private original, and commit the document, file metadata, processing job, and outbox row in PostgreSQL. The API returns HTTP `202` with `document_id`, `job_id`, and the current factual stage.

The API outbox dispatcher polls PostgreSQL and publishes only the job ID to Redis. Celery workers load organisation, owner, visibility, object key, revision, cancellation state, and model-call budget from PostgreSQL. Redis is transport, not source of truth. If publication fails, the outbox row remains pending with bounded backoff and is retried after the broker recovers or the API restarts.

Worker stages are:

1. `uploaded`
2. `queued`
3. `parsing`
4. `extracting`
5. `embedding`
6. `indexing`
7. `ready` or `needs_review`

`failed` and `cancelled` are terminal until an authorised action occurs. Search and RAG query only `ready` and `needs_review` records. Text, chunks, and extraction endpoints return `409` while content is unpublished. The final content, intelligence, chunks, embeddings, and state are replaced in one short database transaction, preventing a partial index from becoming visible.

## Dependency choices

- Celery `5.7.0` supports Python 3.12 and Redis. Tasks use late acknowledgement, worker-loss rejection, prefetch `1`, a two-process default, process recycling, soft/hard time limits, and graceful soft shutdown.
- Redis `8.2.12-alpine` is pinned in Compose. It is internal-only, uses AOF persistence and `noeviction`, and has a health check. PostgreSQL remains authoritative.
- `boto3 1.44.20` uses Cloudflare R2's S3-compatible endpoint with `region_name="auto"`, bounded SDK timeouts, and server-side presigned GET URLs.

These choices follow the official [Celery worker/configuration documentation](https://docs.celeryq.dev/en/stable/userguide/configuration.html), [Redis Docker documentation](https://redis.io/docs/latest/operate/oss_and_stack/install/install-stack/docker/), and [Cloudflare R2 boto3 and presigned URL documentation](https://developers.cloudflare.com/r2/examples/aws/boto3/).

## Local operation

Copy the example environment files and keep actual values uncommitted. The development adapter stores private objects under `backend/data/private-objects` with directories mode `0700` and files mode `0600`.

```bash
docker compose up -d db redis

cd backend
./.venv/bin/pip install -r requirements.txt
./.venv/bin/alembic upgrade head
./.venv/bin/uvicorn api:app --host 127.0.0.1 --port 8002
```

In another backend terminal:

```bash
./.venv/bin/celery -A app.worker.celery_app.celery_app worker \
  --loglevel=INFO --queues=documents
```

The complete container stack is available with `docker compose up --build`. PostgreSQL binds only to `127.0.0.1:5434`, FastAPI only to `127.0.0.1:8002`, and Redis has no host port. API and worker share the private object volume. Health checks cover PostgreSQL, Redis, FastAPI, and Celery.

For a graceful local shutdown, use `docker compose stop worker api redis db`. Use `docker compose down` only when you intend to remove containers; named database, Redis, and object volumes remain unless `--volumes` is explicitly supplied.

## Cloudflare R2 production setup

1. In Cloudflare, create a dedicated R2 bucket such as `bluknowledge-private-documents`.
2. Keep public development URLs and custom public domains disabled. The application never depends on public bucket access.
3. Create an R2 API token restricted to that bucket with object read/write permission. Do not use an account-wide token.
4. Store the endpoint, bucket, access key ID, and secret only in the backend/worker secret manager.
5. Set:

```dotenv
OBJECT_STORAGE_PROVIDER=r2
R2_ENDPOINT_URL=https://ACCOUNT_ID.r2.cloudflarestorage.com
R2_BUCKET=bluknowledge-private-documents
R2_ACCESS_KEY_ID=...
R2_SECRET_ACCESS_KEY=...
```

6. Do not define any `NEXT_PUBLIC_` R2 value. The browser receives neither R2 credentials nor object keys.
7. Direct browser upload is not used. If the frontend follows presigned downloads with `fetch`, configure R2 CORS for `GET` from the exact production frontend origin only; do not use `*`. Downloads first pass backend authorization and then receive a server-generated GET URL valid for at most five minutes. The local adapter streams through the authenticated API.
8. Verify lifecycle/retention rules against the organisation's legal policy before enabling them. Application deletion removes the database record and attempts immediate object deletion; a storage failure leaves an inaccessible private orphan and emits a sanitized operational error for follow-up.

Object keys contain only a hash of the organisation ID, server-generated document UUID, and validated extension:

```text
organizations/{org_hash}/documents/{document_uuid}/original.pdf
```

User filenames are metadata only and never form a storage path.

## Security and authorization

- Only administrators and members can upload. Viewers cannot create jobs.
- Job list/detail/retry/cancel use the document-manage policy. Unauthorised IDs return `404` to conceal existence.
- Original download re-runs the document-access policy on every request. Presigned R2 URLs are created only after that check.
- Workers accept only a job ID and reload all trusted values from PostgreSQL.
- Active organisation membership and document organisation are rechecked during processing. Deactivation, cancellation, or deletion stops publication safely.
- Duplicate detection is scoped to organisation, uploader, visibility, and checksum. It never merges records with different owners or permission posture and never discloses restricted duplicates to another user.
- File validation checks extension, declared MIME type, PDF signature, Office ZIP structure, size, emptiness, and SHA-256 before storage.
- Logs and API failures use sanitized codes/messages and never include document text, credentials, object URLs, or raw provider errors.

## Idempotency, retries, and model-call limits

The upload identity has a database uniqueness constraint. An optional `Idempotency-Key` provides request-level replay protection. Repeated Celery deliveries return without rebuilding a published record, and the final publish deletes/replaces derivatives atomically, so chunks and intelligence are not duplicated.

Storage and local embedding failures can retry up to the configured job limit with bounded exponential delay. Permanent content failures do not retry. The extraction result is persisted as an intermediate before embedding, allowing a later local-stage retry without repeating the model call.

External inference cannot be made exactly-once across a worker crash and a third-party API: a crash can occur after the provider accepts a request but before PostgreSQL records the response. The worker increments `model_call_attempts` before the call and defaults `max_model_calls` to one. If the outcome is ambiguous and no intermediate exists, automatic processing stops with `model_call_recovery_required`; another paid call requires deliberate operational review. Job records retain model attempts, duration, available input/output token counts, total processing duration, worker/task identifiers, attempt history, and per-stage timestamps. Celery results expire after one hour because they are diagnostic only.

## Failure recovery

- **Broker unavailable:** leave the API running after Redis recovers. Pending outbox rows are retried automatically. Inspect `task_outbox.last_error`, `publish_attempts`, and `next_attempt_at` if publication remains stuck.
- **Worker unavailable:** jobs remain `queued`; start a worker. Redis visibility timeout is 30 minutes.
- **Worker crash:** late acknowledgement permits redelivery. An active database state older than `PROCESSING_STALE_SECONDS` is marked `failed` with `worker_lost`; use the authorised retry action after checking model-call state.
- **Failed job:** review the sanitized failure code/message in the Processing screen or API, then use `POST /api/processing/jobs/{id}/retry`. Jobs with an ambiguous exhausted model budget reject automatic/manual retry until an operator deliberately changes the budget after review.
- **Cancel:** `POST /api/processing/jobs/{id}/cancel`. Queued work is marked cancelled immediately; running work observes the database cancellation before its next stage. Abandoned local/R2 originals are deleted when cancellation completes.
- **Storage unavailable:** do not change the database object key. Restore access and retry transient jobs. Missing originals require manual recovery from backup.
- **Outbox dispatcher unavailable:** restart any API instance. `FOR UPDATE SKIP LOCKED` permits multiple API replicas without normally publishing the same row concurrently.

Use `TERM` for worker shutdown and allow at least the configured 30-second soft-shutdown window. Do not use `KILL` except as a last resort.

## Database backup, migration, and rollback

Always back up before migration:

```bash
PGPASSWORD=... pg_dump -h 127.0.0.1 -p 5434 -U bluknowledge \
  -d bluknowledge -Fc -f /secure/path/bluknowledge-pre-phase43.dump

cd backend
./.venv/bin/alembic upgrade head
```

Revision `20261208_02` maps legacy `indexed` records to `ready`, sets processing revision `1`, and marks all pre-storage records with `metadata_json.legacy_without_original=true`. It does not invent original object references. Rollback is `alembic downgrade 20261208_01`; take another backup first and understand that Phase 4.3 job/file tables are removed by the downgrade.

## Verification

The ordinary suite is fully offline and makes no OpenAI or R2 request:

```bash
cd backend
TEST_DATABASE_URL=postgresql+psycopg://.../disposable_database ./.venv/bin/pytest -q

cd ../frontend
npm test
npm run typecheck
npm run lint
npm run build
```

The opt-in broker test uses disposable PostgreSQL plus a local Redis and a mocked extraction/embedding provider:

```bash
RUN_REDIS_INTEGRATION=1 \
TEST_DATABASE_URL=postgresql+psycopg://.../disposable_database \
CELERY_BROKER_URL=redis://127.0.0.1:6379/0 \
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/1 \
./.venv/bin/pytest -q tests/test_redis_celery_integration.py
```

It verifies upload → private storage → PostgreSQL job/outbox → Redis → Celery → parsing → mocked extraction → embeddings → atomic database publish. The database-backed suite additionally proves that an ungranted viewer cannot access the restricted file, job, text, chunks, search result, or downstream citation source. Test cleanup is scoped to disposable synthetic records and temporary object directories.

## Production-readiness checklist

- [ ] Private R2 bucket exists and public access is disabled.
- [ ] Bucket-scoped R2 token is stored in the backend/worker secret manager.
- [ ] Production Redis is private, authenticated/TLS-protected where supported, persistent, monitored, and sized with `noeviction` semantics.
- [ ] PostgreSQL backup/restore and point-in-time recovery are tested.
- [ ] API and worker deployments use the same release and migration revision.
- [ ] Worker memory/concurrency/time limits are load-tested with representative documents.
- [ ] Alerts cover queue age, pending outbox age, failure rate, worker liveness, storage failures, and stale jobs.
- [ ] Model budgets, provider timeouts, data-processing terms, and paid-call approval are documented.
- [ ] Retention, deletion, legal hold, and orphan-object reconciliation procedures are approved.
- [ ] Clerk production instance, organisation allowlist, roles, and authorised parties are reverified.
- [ ] End-to-end acceptance is repeated against production-like R2 and Redis without real confidential documents.

Until every applicable item is complete, production readiness is **NO-GO** even though local implementation and operation are **GO**.
