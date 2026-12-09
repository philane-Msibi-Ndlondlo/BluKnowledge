# Phase 5.1 production-readiness runbook

This document describes the release candidate prepared on 8 December 2026. It is an operational plan and verification record, not authority to create infrastructure, change DNS, modify Clerk, transmit traces, or spend money.

## Architecture and trust boundaries

```text
Internet
   |
   | HTTPS only
   v
Nginx reverse proxy ----> Next.js standalone frontend
   |
   +--------------------> FastAPI API
                              | exact-origin CORS, Clerk JWT and organisation RBAC
                              |
                   +----------+----------+
                   |                     |
                   v                     v
              PostgreSQL             private R2
             + pgvector             original files
                   ^
                   |
          transactional outbox
                   |
                   v
                Redis <------ Celery worker
                              Docling, OCR, local embeddings,
                              atomic index publication
```

Only Nginx publishes host ports. PostgreSQL, Redis, API, worker, outbox publisher, and frontend are on private Compose networks. The `data` network is internal. R2 credentials exist only in backend processes. Browser downloads are authorised by the API before a short-lived presigned URL is issued.

## Release contents

- `docker-compose.production.yml`: PostgreSQL/pgvector, authenticated Redis, API, worker, outbox publisher, frontend, and Nginx.
- `backend/Dockerfile`: multi-stage Python 3.12 build, CPU-only PyTorch, Tesseract, non-root runtime, and persisted model caches.
- `frontend/Dockerfile`: multi-stage Node 24 build and non-root Next.js standalone runtime.
- `deploy/nginx/templates/default.conf.template`: HTTPS termination, HTTP redirect, security headers, upload limit, and proxy timeouts.
- `deploy/production.env.example`: placeholder-only release settings.
- `deploy/scripts/backup-postgres.sh` and `restore-postgres.sh`: protected custom-format backup and guarded isolated restore.
- `backend/scripts/reconcile_storage.py`: dry-run database/object inventory reconciliation; deletion requires explicit confirmation.
- `/api/health/live` and `/api/health/ready`: content-free liveness and dependency readiness checks.

## Container build and startup verification

Both production images completed full multi-stage builds on the local Apple arm64 host. The backend build uses the official CPU-only PyTorch and torchvision wheels, runs `pip check`, imports the embedding/reranking stack as a build gate, and includes Tesseract 5.3. The frontend build produced the Next.js standalone server. Neither runtime image contains an application secret.

| Image | Docker content size | Local unpacked display | Runtime user |
| --- | ---: | ---: | --- |
| Backend/API/worker/outbox | 729,923,192 bytes (696 MiB) | 3.23 GB | `bluknowledge` |
| Frontend | 77,133,758 bytes (73.6 MiB) | 307 MB | `nextjs` |

The cold frontend image build took about four minutes. A clean backend build took about 18 minutes, dominated by CPU ML/document dependencies; cached rebuilds were materially faster. The disposable release stack reached healthy database, authenticated Redis, migration, API, frontend, Celery worker, and outbox states in about two minutes on the first model-loading start. A warm recreation after health-check corrections completed in 14 seconds.

Measured steady-state snapshot after startup:

| Service | Memory |
| --- | ---: |
| API | 596 MiB |
| Celery worker, concurrency 1 | 540 MiB |
| Outbox publisher | 329 MiB |
| Next.js | 50 MiB |
| PostgreSQL | 35 MiB |
| Redis | 12 MiB cgroup usage; 1.69 MiB logical dataset/process allocation reported by Redis |

Readiness and liveness returned HTTP 200 with request IDs and restrictive security headers; `/sign-in` returned HTTP 200. Celery returned `pong`, Redis used `noeviction`, and PostgreSQL showed three connections. A controlled worker stop/start reconnected successfully and returned `pong` without changing database or object state. These figures are one idle local snapshot, not a capacity guarantee.

## Environment and secret handling

Copy `deploy/production.env.example` to a root-owned file outside the repository, set mode `0600`, and point `PRODUCTION_ENV_FILE` at it. Never put real values in Compose, an image build argument other than the public Clerk publishable key, shell history, screenshots, or source control.

Production startup fails closed when required settings are absent, placeholders are present, R2 is not selected, origins/Clerk parties are not exact HTTPS origins, trusted hosts are not exact, rate limiting is disabled, the external outbox publisher is disabled, or the frontend deployment identifier is absent.

Required groups are:

- Database: `POSTGRES_*`, `DATABASE_URL`, `POSTGRES_BACKUP_URL`.
- Queue: password-protected `REDIS_URL`, broker and result URLs.
- Identity: production Clerk publishable/secret keys, one allowed organisation ID, exact authorised party, exact CORS origin, exact host.
- Frontend release identity: a unique `DEPLOYMENT_ID` per immutable deployment so Next.js clients do not mix assets across releases.
- AI: OpenAI key/model, timeout, one local embedding model, optional pricing JSON.
- Storage: private R2 endpoint, bucket, bucket-scoped access key and secret, short URL lifetime.
- Optional trace export: disabled by default; EU endpoint, project, and key only after approval.

During Phase 5.1 diagnostics, active OpenAI and Hugging Face token values were printed into the agent's diagnostic transcript. Treat both as compromised and rotate them immediately; rotate any other credential that may have appeared in the same diagnostic output. This is a critical operational incident and an explicit production blocker. No secret value is reproduced in this report.

Use the hosting platform's secret manager or protected environment file. Keep development and production Clerk, database, Redis, R2, and OpenAI credentials separate. The local `backend/.env` organisation name also needs shell-safe quoting before it is used with `source`; production tooling should consume the env file directly without echoing values.

## Deployment procedure

### Pre-deployment

1. Choose and approve the hosting provider and domain. Provision enough CPU, memory, disk, and outbound access; do not expose database or Redis ports.
2. Create a private R2 bucket with public access disabled. Create a bucket-scoped token with object read/write/delete only. Set retention/lifecycle rules after business approval.
3. Configure the Clerk production instance for invitation-only access, the exact organisation, production HTTPS origin, Google OAuth redirect URI, and MFA policy. Keep at least two tested administrators before enforcing MFA.
4. Install a trusted TLS certificate in the protected certificate directory. Confirm certificate renewal ownership and alerting.
5. Create the protected environment file and validate it without printing values.
6. Back up the database and verify the backup archive list. Record the current Alembic revision.
7. Run backend/frontend tests, dependency audits, image builds, and `docker compose ... config --quiet`.
8. Pre-populate the named model cache in a controlled maintenance task. Do not allow every worker to download and duplicate models during startup.

### Release

1. Pull the reviewed source revision and build immutable image tags.
2. Start PostgreSQL and Redis; wait for health checks.
3. Run `alembic upgrade head` once as a release task. Do not run concurrent migrations from web replicas.
4. Start the outbox publisher and one Celery worker with concurrency one. Confirm their database and Redis connectivity.
5. Start the API; require `/api/health/live` and `/api/health/ready` to pass.
6. Start the frontend, then Nginx. Confirm HTTP redirects to HTTPS.
7. Execute post-deployment smoke tests: sign-in, dashboard, authorised search, synthetic upload, processing completion, grounded answer/citation, original download, permission denial, analytics, and sign-out.
8. Observe errors, queue age, memory, database connections, token usage, and costs for at least one normal processing cycle before increasing worker concurrency.

Example validation, using the real protected environment path:

```bash
PRODUCTION_ENV_FILE=/secure/path/bluknowledge.env \
  docker compose --env-file /secure/path/bluknowledge.env \
  -f docker-compose.production.yml config --quiet
```

### Rollback

- Keep the prior immutable API/frontend image tags.
- Stop new uploads, allow or safely terminate active tasks, then switch application images back.
- Do not downgrade the database automatically. Use a reviewed Alembic downgrade only when the migration explicitly supports it; otherwise restore the pre-release backup to a new database and point the prior application at it.
- Outbox rows and idempotency keys make committed jobs replayable. Never delete pending outbox rows to make a rollback appear clean.
- After rollback, repeat readiness, retrieval, permission, download, and queue smoke tests.

## Infrastructure sizing

The local benchmark used an Apple arm64 host with 10 logical CPUs and 24 GiB RAM, a 12-document/30-chunk dataset, one process, and 20 warmed samples. It measured retrieval, not provider latency or OCR throughput. It is useful for relative sizing only.

| Profile | Suggested resources | Intended use |
| --- | --- | --- |
| Minimum demonstration | 8 vCPU, 16 GiB RAM, 100 GiB SSD; worker concurrency 1 | Single-user interview demo with synthetic files and low queue depth. Managed PostgreSQL/Redis is preferable if available. |
| Initial production | Web/API node 4 vCPU/8 GiB; worker node 8 vCPU/16 GiB; PostgreSQL 4 vCPU/16 GiB/250 GiB; Redis 1 GiB; private R2 | Small team, low concurrent OCR, one worker process initially. Keep API and OCR memory failure domains separate. |
| Scalable | Horizontally replicated 2–4 vCPU API/frontends; 8–16 GiB dedicated workers; managed HA PostgreSQL and Redis; autoscaling by queue age | Add workers only after measuring model duplication, cache hit rate, database connections, and R2 throughput. Partition queues if OCR and non-OCR latency diverge. |

The production Compose caps the API at 3 GiB, worker at 6 GiB, outbox at 512 MiB, frontend at 768 MiB, PostgreSQL at 2 GiB, and Redis at 512 MiB. These are guardrails, not evidence of capacity. A warmed local retrieval process peaked near 581 MiB RSS; Docling, OCR, image tensors, and duplicated embedding/reranking models can require several additional GiB. Keep worker concurrency at one until representative files show safe headroom. The local root filesystem fell below 1 GiB free during repeated cold builds. That is insufficient even for reliable release assembly: use at least 100 GiB total SSD and keep materially more than 20 GiB free before a cold ML image build.

## Measured local retrieval performance

Twenty warmed, sequential samples were run against 12 documents and 30 chunks. External inference was not called.

| Operation | Mean | Median | P95 | P99 |
| --- | ---: | ---: | ---: | ---: |
| Database ping | 3.042 ms | 3.276 ms | 4.182 ms | 4.362 ms |
| Semantic retrieval | 18.397 ms | 17.663 ms | 23.460 ms | 29.824 ms |
| Hybrid retrieval | 73.388 ms | 64.007 ms | 124.729 ms | 177.492 ms |
| Reranking portion | 46.697 ms | 38.133 ms | 102.309 ms | 153.080 ms |
| Context selection | 0.182 ms | 0.186 ms | 0.231 ms | 0.253 ms |

Process CPU time during the samples was 0.669 seconds and peak RSS was 609,320,960 bytes. Hybrid reranking is the visible local bottleneck. Provider generation, ingestion duration, sustained queue throughput, Redis memory under load, PostgreSQL pool saturation, and multi-worker OCR memory remain to be measured with representative synthetic workloads before capacity claims are made.

## Redis, Celery, and outbox operations

- Redis requires authentication, is reachable only on the internal network, uses AOF `everysec` plus periodic snapshots, and uses `noeviction` to avoid silently losing broker data. Use provider TLS when traffic crosses a trusted private host boundary.
- Tasks use JSON, late acknowledgements, rejection on worker loss, prefetch one, visibility timeout 1,800 seconds, hard/soft time limits, two task retries, bounded broker retries, and child recycling/memory caps.
- Ingestion begins with durable PostgreSQL job and outbox rows. The separate publisher retries Redis delivery. A Redis outage therefore leaves a committed job pending rather than losing it.
- Indexing is staged and published atomically. Retry/idempotency guards prevent duplicate active chunks and prevent incomplete indexes becoming visible.
- A graceful stop allows the worker up to 60 seconds and the publisher 30 seconds. Jobs left in processing are recovered by the stale-job loop.
- Cancellation is cooperative at durable state transitions; it cannot interrupt every native OCR operation immediately.

Backlog response: alert on oldest pending age, pause new bulk uploads when critical, diagnose worker health and Redis first, then scale one worker at a time while watching memory and database connections. Never purge the queue without reconciling outbox and processing-job state.

## R2 configuration and reconciliation

R2 remains an approval-gated external dependency. Required controls:

- public bucket access and custom public domains off;
- a dedicated bucket-scoped token with object read/write/delete only;
- backend-only credentials and organisation-prefixed keys;
- presigned downloads limited to 300 seconds by default and bounded to 1–900 seconds;
- approved lifecycle/retention policy, versioning strategy, and audit ownership;
- synthetic upload/download/checksum/delete verification before production acceptance.

Run storage reconciliation dry first. It reports database references without objects and objects without database references. Deletion requires the exact confirmation flag; review every orphan and backup/retention obligation before applying it. Interrupted local writes use a temporary `.uploading` name; R2 object puts carry a SHA-256 metadata value. Presigned URLs cannot be individually revoked after issuance; use a short lifetime, rotate credentials for a broad incident, and remove/deny the underlying object where appropriate.

## Backup and disaster recovery

The database custom-format backup includes metadata, embeddings/vector values, conversations, jobs, grants, feedback, analytics, and outbox state. R2 originals require a separate bucket/versioning/replication policy. Protect environment configuration through the platform secret manager and a separately controlled recovery copy.

Recommended starting objectives:

- PostgreSQL: daily full backup plus provider point-in-time recovery where available; 30 daily and 12 monthly copies; RPO 15 minutes with WAL/PITR, otherwise 24 hours; RTO 4 hours.
- R2: object versioning/retention appropriate to policy, daily database-to-object reconciliation, and quarterly recovery exercise; RPO 24 hours; RTO 8 hours.
- Configuration: export after every approved change; keep encrypted and access-audited.

The backup script creates mode-`0600` dump/checksum files under a mode-`0700` directory and validates the archive list. Restore requires an isolated target and exact confirmation string. After restore, verify migration revision, table counts, constraints, vector dimensions/non-null counts, orphan relationships, retrieval, authorisation, and object reconciliation before promotion.

The Phase 5.1 exercise restored a protected development backup into an isolated database without overwriting development data. Revision `20261208_03` and counts matched: 12 documents, 30 chunks, 2 intelligence rows, and zero conversations/messages/citations/feedback/executions/jobs/files/outbox rows in that dataset. No invalid document/chunk vectors or orphan files were found. A read-only semantic retrieval returned five content-bearing results. The backup SHA-256 was `c41e4ebdbf54f45446630bee2511e044c287007646141f8e2fc62be4e461610d`.

## Monitoring and escalation

| Signal | Warning | Critical / action |
| --- | --- | --- |
| API availability | one readiness failure | two consecutive failures or >2% 5xx for 5 min; page operator |
| Database/Redis | latency doubles for 10 min | readiness failure; stop uploads and page operator |
| Oldest queued job | >5 min | >15 min; inspect worker/Redis and throttle uploads |
| Stale processing jobs | any over configured 30 min | recovery repeatedly fails; page operator |
| Failed ingestion | >2% over 15 min | >5% over 15 min; pause uploads |
| Model/citation failures | >2% over 15 min | >5% or sustained no-evidence anomaly; disable affected flow and investigate |
| Cost budget | 80% monthly budget | 100%; disable/limit paid generation under incident policy |
| Disk | 70% | 85%; page and expand/clean safely |
| Backup age | >26 h | >36 h or failed verification; page operator |
| PostgreSQL connections | 75% | 90%; shed load before exhaustion |
| Redis memory | 70% | 85%; investigate backlog/result retention; do not enable eviction |
| Storage errors | any sustained for 5 min | writes/downloads failing; pause uploads and page operator |

Alert payloads may contain request IDs, job state, durations, and counts, but not prompts, answers, excerpts, credentials, user identifiers, object keys, or document identifiers. First responder confirms customer impact and contains writes; application owner diagnoses; infrastructure owner restores dependencies; security owner handles credential/access incidents. Record a timeline and conduct a post-incident review for critical events.

## Security verification matrix

| Boundary | Control | Phase 5.1 status |
| --- | --- | --- |
| Registration | Clerk invitation-only and production MFA settings | Dashboard procedure documented; external configuration not changed or independently verified |
| Tenant/role | one allowed organisation, server-side role checks | Implemented and regression-tested locally |
| JWT | Clerk verification plus exact authorised party | Implemented; production issuer/key/origin not externally verified |
| Browser origin | exact HTTPS CORS and trusted host | Fail-closed production validation added |
| Data isolation | user/org filters, grants, conversation ownership, historical revalidation | Regression coverage present; authenticated role matrix still needs browser evidence |
| Files | private adapter, API-authorised downloads, short presigned URLs | Implemented; live R2 verification pending approval |
| Worker | private network, authenticated Redis, bounded retries/time/memory | Configured; release-container recovery test recorded separately |
| Input/output | MIME/content checks, 10 MiB file limit, 11 MiB request cap, Markdown rendered safely | Implemented; Nginx cap is 12 MiB to include multipart overhead |
| Abuse/cost | per-user/org Redis limits and model-call/job budgets | Implemented; production thresholds require observation |
| HTTP | TLS redirect, HSTS, no-sniff, frame denial, restrictive referrer/permissions | Configured; certificate/domain pending |
| Errors/secrets | generic 500/503 responses, protected env, no secrets in images | Implemented and image/config checks prepared |
| Dependencies | npm and Python advisory audits | No known advisories at verification time; licences need release-owner review |
| Prompt injection | retrieved text treated as evidence, structured output and citation validation | Existing controls retained; no model can guarantee immunity |

JWTs cannot normally be revoked instantly without session checks; keep lifetimes short, revoke the Clerk session/user, and rotate/signing credentials for an issuer-wide incident. Already issued R2 presigned URLs remain valid until expiry unless the object/credential is invalidated, so keep lifetimes short and never issue public objects.

MFA rollout checklist: verify a second administrator, enable MFA in the production Clerk instance, decide required factors and recovery-code policy, test enrolment/recovery in a non-owner account, communicate the change, retain a break-glass process, and only then enforce it. No Clerk setting was changed during Phase 5.1.

## Dependency and licence review

`npm audit` reported zero known vulnerabilities across 772 packages. `pip-audit` reported no known vulnerabilities for the pinned backend requirements. These are point-in-time advisory checks, not a warranty. The frontend toolchain reports that ESLint 9.39.5 is outside its support window; this is a P2 maintenance item, not a justification for an unreviewed major upgrade.

The inventory includes notice or reciprocal terms that require release-owner review: `certifi` and `tqdm` report MPL-2.0 terms; `orjson` reports MPL-2.0 plus Apache/MIT alternatives; `psycopg`/`psycopg-binary` report LGPL-3.0-only; Sharp's bundled libvips packages report LGPL-3.0-or-later or mixed Apache/LGPL/MIT terms; `axe-core` and Lightning CSS variants report MPL-2.0. Several Python distributions expose incomplete or `UNKNOWN` licence metadata. This is not a legal conclusion.

Before commercial production, retain a generated dependency bill of materials and have the release owner/counsel review transitive licences, especially model licences, OCR/document libraries, fonts, and any copyleft or notice obligations. Re-run both advisory and licence inventories for every release.

## Regression and defect record

Final automated evidence:

- backend: 67 passed, 1 deliberately skipped in the normal suite; the skipped real Redis/Celery test was then enabled separately and passed;
- frontend: 14 passed across five test files, including viewer/member direct-route denial for privileged pages; TypeScript and ESLint passed;
- Next.js: production compilation, type checking, page generation, standalone output, and the final frontend image build all passed with deployment ID `phase51-local-auth-v3`. The image build itself ran the 14-test frontend gate before compilation. An earlier redundant host build reached standalone copying and then failed with `ENOSPC` because the workstation had less than 1 GiB free;
- images and integration: both images built; all six long-running/release services plus migration reached their expected healthy/completed states;
- database: Alembic current/head `20261208_03`, no drift; protected backup restored and retrieval verified;
- retrieval evaluation: 7/7 hit at 5 and evidence coverage 1.0, recall at 5 of 1.0, MRR 0.7190; administrator received results and viewer received none;
- dependency advisories: npm and pinned Python lists reported zero known vulnerabilities at the time of verification.

Defect ledger: P0 application defects **0**. P1 **7 resolved**: CPU ML image selection/torchvision compatibility; omitted direct runtime splitter dependency; disk-exhaustion build integrity and duplicated environment layer; release-harness Clerk/background-process health configuration; Clerk organisation-task redirect compatibility; Next.js asset-version skew protection through `DEPLOYMENT_ID`; and default-deny navigation/direct-route enforcement for Processing and Analytics. P2 **3**: stale evaluator fixture resolved; ESLint support-window warning open; direct chunked API bodies rely on the supported Nginx topology for the final cap. The workstation free-space condition is an open operational prerequisite, not an application defect. The credential exposure described above is a critical operational incident, not a code defect, and remains open until rotation is confirmed.

## Authenticated browser acceptance

Brave was used with the approved `philane@bluitech.co.za` account in the Blu I Tech organisation. The authenticated viewer session reached the dashboard and assistant with `API connected`, zero authorised documents, and no unauthorised records. Documents and Collections exposed no create/upload controls. Processing and Analytics were absent from viewer navigation, and direct visits returned explicit access-restricted states without mounting privileged data requests. No paid AI request, upload, R2 operation, or external trace export was made.

Desktop and 390-pixel responsive layouts were visually verified. The phone layout collapsed the sidebar to a navigation trigger, stacked the assistant controls, and showed no horizontal clipping. Privacy-redacted evidence is stored in `docs/evidence/phase-5-1-dashboard-viewer-redacted.png` and `docs/evidence/phase-5-1-assistant-viewer-redacted.png`. The browser console contained only the expected warning that the local Clerk development instance must not be used for production.

## Known limitations and production blockers

- Live private R2 upload/download/expiry/deletion/recovery is not verified without approved credentials and resources.
- The authenticated Brave viewer matrix and phone layout passed. Administrator/member browser acceptance, Clerk production MFA/invitation controls, domain, OAuth callback, and certificate remain unverified.
- Live OpenAI conversational workflow and real usage/cost accounting were not run without explicit paid-call approval. The minimal planned workflow is three paid generation calls: one classification/extraction call and two answer calls; current deterministic follow-up rewriting adds no paid call.
- External EU LangSmith export was not transmitted without explicit approval. Local content-free telemetry and failure isolation remain available.
- Provider latency, sustained ingestion/queue throughput, concurrent OCR memory, database pool saturation, and Redis memory under load need a representative pre-production exercise.
- Request bodies without `Content-Length` are ultimately capped at Nginx in the release topology; direct API exposure is unsupported.
- Presigned URLs and short-lived JWTs have the revocation limitations described above.
- Production hosting, DNS, certificates, secret manager, backup destination, R2 lifecycle, and operational on-call ownership require approved choices.
- The OpenAI and Hugging Face credentials exposed during diagnostics must be rotated and dependent services retested before any release.
- Local host development dependencies were removed to recover disk space after container verification; run `pip install -r backend/requirements-dev.txt` in the backend virtual environment and `npm ci` in `frontend` before resuming host-based development.

These blockers mean production deployment remains **NO-GO** even when the local release candidate is otherwise healthy.

