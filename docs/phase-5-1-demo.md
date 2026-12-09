# Phase 5.1 interview demonstration

Use only synthetic documents. Prepare one small agreement with a distinctive identifier such as `SYNTH-BK-5107`, a value such as `R 451,907.13`, a named renewal date, and an explicit termination clause. Keep a deterministic seeded fixture and screenshots available when network or live model access is unavailable.

## Five-minute script

1. **Security and scope (30 seconds).** Sign in to the allowed Blu I Tech organisation. Explain that every query, file, citation, and conversation is rechecked server-side against organisation, role, ownership, and document grants.
2. **Upload and processing (45 seconds).** Upload the synthetic agreement. Show the durable processing job moving through extraction, intelligence, embedding, and publication. Explain that PostgreSQL/outbox state survives Redis outages and that incomplete indexes are never published.
3. **Intelligence and retrieval (60 seconds).** Open the document details and show classification and structured fields. Search the distinctive agreement identifier and amount; point out semantic plus lexical retrieval and reranking.
4. **Grounded conversation (90 seconds).** Ask for the renewal amount/date and why. Open the citation to the exact source. Ask “What happens if we cancel it early?” to demonstrate conversational context. Rename the conversation, reload, and show persistence.
5. **Permission and operations (75 seconds).** Revoke the synthetic document grant and show that search/download/citation access is denied and historical evidence is redacted. Restore the grant if the demo reset procedure allows. Submit feedback, show content-free analytics/latency/token/cost fields, then sign out.

State plainly which mode is running: real OpenAI generation only after paid-call approval; local embeddings/reranking; or deterministic mock responses. Never imply a mock is live inference.

## Fifteen-minute technical walkthrough

1. **Architecture (2 minutes).** Trace HTTPS through Nginx, Next.js, FastAPI, PostgreSQL/pgvector, private R2, transactional outbox, authenticated Redis, and one Celery worker. Explain why the API and worker have separate memory limits.
2. **Identity and authorisation (2 minutes).** Show invitation-only Clerk intent, organisation allowlist, administrator/member/viewer permissions, grants, owner-only conversations, and historical permission revalidation. Mention short-lived JWT and presigned URL revocation limits.
3. **Reliable ingestion (3 minutes).** Upload the fixture; show checksum/MIME validation, durable job/outbox commit, retry/idempotency, Docling/OCR, structured intelligence, local embeddings, staged chunks, and atomic publication. Explain Redis outage and worker-crash recovery.
4. **Retrieval and RAG (3 minutes).** Compare semantic and hybrid search, explain reranking/context selection, ask two related questions, inspect structured citations, and demonstrate insufficient-evidence behaviour.
5. **Privacy and observability (2 minutes).** Show local execution stages, latency, token usage, estimated cost, feedback, and alerts. Explain that optional LangSmith exports measurements/status only and is disabled unless approved.
6. **Operations (2 minutes).** Show liveness/readiness, private networking, non-root images, resource caps, backup/restore evidence, and monitoring thresholds.
7. **Limits and next gate (1 minute).** Say that production remains blocked on approved hosting/domain/TLS, Clerk production verification, private R2 verification, authenticated role/browser evidence, and any approved live AI/trace test.

## Deterministic fallback

- Use the seeded synthetic fixture and mock only external generation. Keep real authentication, database persistence, local retrieval, citations, permissions, outbox state transitions, analytics persistence, and UI navigation.
- Precompute the classification, extracted fields, two grounded answers, citations, token counts, and synthetic provider latency. Label every mocked field in the demo notes.
- If the worker cannot download models, mount the prepared model cache and use an already indexed fixture. Do not silently download during the interview.
- If Clerk/network access is unavailable, use a recording or screenshots from a previously authorised session and explain that the live identity provider is unavailable; do not bypass authentication in a production-like build.
- Reset by deleting only the explicitly identified synthetic document/conversation through normal application controls. Never reset the shared development database.

## Pre-demo checklist

- Confirm the exact origin is `http://localhost:3000` for local demonstration and API is ready.
- Confirm PostgreSQL/Redis/worker/outbox health, adequate free disk, and warm model cache.
- Confirm the synthetic file contains no confidential data and its identifier is unique.
- Confirm the user role and grants required for each step; keep separate authorised role accounts if the matrix will be shown.
- If live generation is approved, confirm the three-call budget, disabled automatic retries, budget limit, and provider status.
- Open the dashboard, processing, assistant, search, documents, collections, analytics, and settings routes in advance without exposing secrets.
- Keep the deterministic fallback and this script available offline.

