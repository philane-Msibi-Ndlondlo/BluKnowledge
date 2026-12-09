# Phase 4.4 conversational RAG and observability

## Scope and guarantees

Phase 4.4 adds private multi-turn conversations, conditional follow-up resolution, an explicit bounded LangGraph workflow, interactive citations, feedback, and organisation-level operational analytics. PostgreSQL is authoritative for conversations, messages, citations, feedback and execution metrics. Redis remains limited to Phase 4.3 document processing.

This phase does not add token streaming. The API returns only a fully parsed, citation-validated final answer. The interface may display indeterminate stage names while waiting, but never presents unvalidated generated text. There is no Google Drive integration, voice, billing, fine-tuning, multi-agent workflow, Kubernetes, microservice split or public deployment.

## Workflow

`ConversationWorkflow` is a single, bounded `StateGraph` with these nodes:

1. `validate_request` enforces question and retrieval limits.
2. `select_history` caps history at eight permission-checked messages.
3. `decide_rewrite` detects context-dependent follow-ups.
4. `rewrite_query` deterministically combines the follow-up with at most two prior user questions. Standalone questions skip this node.
5. `retrieve` runs the existing permission-filtered semantic and keyword search, reciprocal-rank fusion, duplicate collapse, neighbour expansion and reranking.
6. `select_context` applies the existing bounded context budget.
7. `generate` uses the existing structured OpenAI response schema and financial/citation safeguards.
8. `validate_citations` independently checks source IDs and verbatim quotation membership.
9. `persist` saves the validated outcome and local execution metrics.

There are no graph loops, autonomous tools, subagents, automatic paid-call retries or LangGraph checkpointer. Application tables in PostgreSQL are the durable state.

## Historical permission fail-safe

Conversations are owner-only within the active organisation. An administrator does not inherit access to another user's conversation.

Every historical assistant answer is treated as untrusted stored data. Before display or reuse:

- every citation must still point to an existing, published chunk;
- the current Clerk-derived context must still pass `document_access_clause`;
- the stored quotation must still occur in the current chunk text;
- a completed answer must have at least one valid citation.

If any check fails, the answer is replaced with a generic access-changed notice, citations are removed, and the answer is excluded from follow-up context. Deleted documents produce the same fail-closed result. User-authored messages remain visible to their owner. Citation detail and original-file download use fresh authorization checks.

## Persistence and retention

The `20261208_03` migration adds:

- `conversations` and ordered `conversation_messages`;
- `conversation_citations` with document/chunk foreign keys and provenance snapshots;
- `message_feedback` with one current label per user and message;
- `ai_executions` for stage timing, status, token usage and cost metadata.

Deleting a conversation cascades through its messages, citations and feedback. Aggregate execution rows are retained for operational reporting, but conversation/message links are cleared and the stored retrieval query is explicitly scrubbed. Audit records retain only operation metadata and counts, never message content.

Concurrent questions in one conversation are rejected while an assistant message is pending. A required idempotency key makes a completed submission replay-safe.

## Analytics definitions

`GET /api/analytics/ai` is restricted to the administrator role and filtered to the active organisation. It reports:

- question and execution counts;
- completed, insufficient-evidence, citation-failed, failed and cancelled statuses;
- average, median, p95 and p99 total durations;
- reported input/output/total tokens and explicit unknown counts;
- Decimal cost estimates only when both usage and configured model pricing are known;
- model, feedback, stage-latency and document-processing aggregates.

These are operational measurements. They do not establish factual accuracy. Retrieval evaluation is `null` until a production evaluation record exists.

Configure prices as JSON in `MODEL_PRICING_USD_PER_MILLION_JSON`, for example:

```text
{"model-name":{"input":"1.25","output":"5.00"}}
```

## LangSmith and local diagnostics

LangSmith is disabled by default. Set `LANGSMITH_ENABLED=true` and supply an API key only after privacy and account approval. The endpoint is restricted to the official US or EU SaaS URL; the example uses `https://eu.api.smith.langchain.com`.

External traces contain only character/message counts, stage names, durations, status and source/citation counts. Prompts, answers, quotations, titles, document IDs, user IDs and organisation IDs are not sent. A tracing failure never changes the saved answer. PostgreSQL `ai_executions` remains the authoritative diagnostic record.

## API summary

- `GET/POST /api/conversations`
- `GET/PATCH/DELETE /api/conversations/{id}`
- `POST /api/conversations/{id}/messages`
- `GET /api/conversations/{id}/citations/{citation_id}`
- `PUT /api/conversations/{id}/messages/{message_id}/feedback`
- `GET /api/analytics/ai`

The earlier stateless `POST /api/ask` remains available for compatibility.

## Operations and verification

Before migrating a non-disposable database:

1. Stop write traffic.
2. Create and verify a database backup.
3. Record document, chunk and intelligence row counts.
4. Run `alembic upgrade head`.
5. Confirm revision `20261208_03`, unchanged legacy counts and zero orphaned foreign keys.
6. Run the backend and frontend verification commands in the root README.

Tests use mocked OpenAI responses. They cover standalone and follow-up routing, owner and organisation isolation, revoked-source redaction, restricted-history exclusion, citation reauthorization, feedback ownership, duplicate and overlapping requests, unknown pricing, safe Markdown, analytics labels and all prior phase behavior. No test makes a paid model or external tracing call.

## Known limitations

- Generation is synchronous and returns a validated final response only. Stopping the browser wait does not guarantee server-side cancellation; reopening the conversation restores any answer that completed.
- Follow-up rewriting is deterministic and intentionally conservative. Ambiguous questions with insufficient evidence return an explicit insufficient-evidence result.
- The dashboard is aggregate-only and does not expose individual users' questions or answers to administrators.
- Production readiness still requires infrastructure-specific load testing, backup/restore drills, monitoring thresholds, retention approval, Clerk production configuration and a reviewed private object-storage deployment.
