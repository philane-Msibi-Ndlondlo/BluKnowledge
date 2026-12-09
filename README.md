# BluKnowledge

BluKnowledge is an organisation-scoped knowledge and document-intelligence workspace for Blu I Tech. It combines private document ingestion and OCR, structured intelligence, permission-aware hybrid retrieval, grounded conversational RAG, validated citations, durable background processing, conversation memory, feedback, and local cost/latency analytics. Phase 5.1 adds a hardened containerised release candidate and operational runbook; external production dependencies still require explicit verification, so this is not an unconditional production-security claim.

## Local setup

1. Copy `backend/.env.example` to `backend/.env` and `frontend/.env.example` to `frontend/.env.local`; replace placeholders locally and never commit either file.
2. Start PostgreSQL and Redis with `docker compose up -d db redis`.
3. In `backend`, create a Python 3.12 virtual environment, install both `requirements.txt` and `requirements-runtime.txt` (or `requirements-dev.txt` for development), and run `alembic upgrade head`.
4. Complete the Clerk dashboard checklist in [`docs/phase-4-2-security.md`](docs/phase-4-2-security.md), using the same exact organisation ID in both environments.
5. Start FastAPI with `uvicorn api:app --host 127.0.0.1 --port 8002` from `backend`.
6. In a second backend terminal, start the worker with `celery -A app.worker.celery_app.celery_app worker --loglevel=INFO --queues=documents`.
7. Install frontend packages and run `npm run dev` from `frontend`; open `http://localhost:3000`.

Existing pre-migration documents remain quarantined with a null organisation. Preview the explicit assignment with:

```bash
cd backend
./.venv/bin/python scripts/assign_legacy_documents.py \
  --organization-id org_replace_me \
  --organization-name "Blu I Tech" \
  --actor-user-id user_replace_me
```

Only after checking the exact Clerk identifiers, add `--apply --confirm ASSIGN_LEGACY_DOCUMENTS`. Ownership is left unset unless `--owner-user-id` is explicitly supplied.

## Verification

```bash
cd backend
./.venv/bin/pytest -q

cd ../frontend
npm test
npm run typecheck
npm run lint
npm run build
```

PostgreSQL integration tests require `TEST_DATABASE_URL` pointing at a disposable database migrated to `head`. No tests make OpenAI requests.

See [`docs/phase-4-4-conversational-rag.md`](docs/phase-4-4-conversational-rag.md) for the conversation workflow, historical permission model, analytics definitions, tracing privacy, verification, and operational runbook. Phase 4.3 processing remains documented in [`docs/phase-4-3-background-processing.md`](docs/phase-4-3-background-processing.md), and Phase 4.2 authorization in [`docs/phase-4-2-security.md`](docs/phase-4-2-security.md).

## Production release candidate

The release topology is defined in `docker-compose.production.yml`. Copy `deploy/production.env.example` to a protected file outside the repository, replace every placeholder, provide trusted TLS certificates, and validate the configuration before starting services. Production startup deliberately fails closed for unsafe origins, placeholders, disabled rate limiting/outbox publishing, or non-private object storage.

Do not deploy before completing the external verification gates. The full deployment sequence, architecture, sizing, security matrix, monitoring thresholds, backup/restore procedure, measured performance, and known blockers are in [`docs/phase-5-1-production-readiness.md`](docs/phase-5-1-production-readiness.md). The five- and fifteen-minute interview walkthroughs and deterministic fallback are in [`docs/phase-5-1-demo.md`](docs/phase-5-1-demo.md).
