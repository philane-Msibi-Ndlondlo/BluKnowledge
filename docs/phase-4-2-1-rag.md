# Phase 4.2.1 RAG defect resolution

## Investigation result

The first paid response was not recorded at the structured-output boundary, so its exact model claims and rejected quotation are unavailable. It proved only that five sources were retrieved and the final response contained zero accepted citations.

Offline reproduction established the following:

- Docling preserved the total value and all four payment rows.
- The recursive chunker produced 10 unique chunks. The payment table spans two adjacent chunks, but every milestone remains in the same chunk as its amount.
- In a single-document probe, semantic retrieval ranked the payment chunks 1st, 2nd and 4th, and reranking retained chunks 2, 3 and 4 within Top-5.
- The development database already contained two byte-identical agreement records. During each live upload there were three copies. Before deduplication, the live-corpus Top-5 contained chunk indexes 2, 2, 5, 5 and 3: only three unique passages, with the final-delivery chunk absent.
- The second controlled paid retest returned one valid total-value claim and citation, but omitted every milestone. Its citation referenced a pre-existing duplicate rather than the newly uploaded record, confirming duplicate-content crowding in the actual corpus.
- The previous citation validator required a byte-for-byte substring. Docling emits padded Markdown table cells, so an otherwise genuine quotation with collapsed table spacing was rejected.
- The previous implementation returned the same zero-citation fallback without logging whether claims were empty, source identifiers were unknown, quotations differed, or the response was incomplete.

The confirmed defects are therefore: overly strict Markdown-whitespace matching, insufficient rejection diagnostics, and failure to collapse identical chunks across duplicate document records before Top-K selection. The exact rejection reason from the first paid call remains unprovable because its raw structured output was not retained.

## Corrected architecture

The permission predicate remains part of the document and chunk SQL queries. Authorised candidates proceed through:

1. chunk semantic search;
2. OR-based PostgreSQL web-search keyword retrieval;
3. reciprocal-rank fusion;
4. deterministic identical-content deduplication;
5. cross-encoder reranking;
6. bounded authorised adjacent-chunk expansion;
7. deterministic context budgeting;
8. OpenAI structured output;
9. per-claim citation validation; and
10. API and frontend evidence rendering.

No post-generation security filtering was introduced. Organisation, ownership and grant checks still run before semantic or keyword candidates are created.

## Retrieval and context behaviour

Natural-language questions previously used `plainto_tsquery`, which required every non-stopword to occur in a chunk. A single absent word could suppress all keyword candidates. Keyword search now uses a safely constructed OR expression through `websearch_to_tsquery`; fusion and reranking continue to control precision.

The seven positive questions in `backend/data/evaluation/agreement_questions.json` were evaluated with cached local embedding and cross-encoder models against an isolated PostgreSQL test database:

| Metric | Previous | Corrected |
|---|---:|---:|
| Hybrid Hit Rate@5 | 100% | 100% |
| Hybrid Precision@5 | 28.6% | 28.6% |
| Hybrid Recall@5 | 100% | 100% |
| Hybrid MRR | 0.719 | 0.719 |
| Required evidence coverage | 100% | 100% |
| Keyword Hit Rate@10 | 14.3% | 100% |
| Keyword evidence coverage | 14.3% | 92.9% |
| Mean hybrid latency | 0.054 s | 0.055 s |

Document extraction, chunk boundaries and stored embeddings were not changed because every required fact and row relationship was intact. The full corpus required retrieval deduplication and neighbour expansion, not reindexing, so existing development documents remain unchanged.

The full-corpus correction retrieves a wider candidate pool, collapses identical chunk content while retaining source provenance, reranks unique passages, and adds at most two already-authorised adjacent chunks for table or section continuity. The corrected read-only development-corpus probe returned seven unique passages and included chunks 2, 3 and 4, restoring the total and every milestone row without changing stored data.

## Citation validation

Citation source identifiers must still match a selected chunk. Quotes must still be present in that chunk. Validation now normalises only deterministic formatting differences: Unicode compatibility forms, whitespace and Markdown table pipe alignment. It does not normalise wording, punctuation or financial amounts.

Claims are validated independently. A valid claim is no longer discarded merely because a sibling claim is invalid. Rejected claims are not presented. Validation also rejects:

- missing citations;
- unknown source identifiers;
- empty or fabricated quotations;
- financial values absent from the cited evidence; and
- claims with no lexical or ordinal relationship to their quotations.

Empty claims, incomplete responses, refusals, parsing failures and citation failures now have distinct outcomes or logged reasons.

## Diagnostics

Structured logs record candidate identifiers and rankings for semantic, keyword, fusion and reranking stages; selected and budget-excluded context identifiers; context character count; stage latency; generation status; claim and citation counts; rejection-reason categories; and token usage when supplied by OpenAI.

Logs do not include questions, document passages, claims, quotations, tokens, credentials or keys.

## Regression and evaluation commands

Run backend tests against an isolated database:

```bash
TEST_DATABASE_URL=<isolated-test-database-url> .venv/bin/pytest -q
```

Run the local retrieval evaluation only against a database whose name ends in `_test`:

```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
TEST_DATABASE_URL=<isolated-test-database-url> \
PYTHONPATH=. .venv/bin/python scripts/evaluate_agreement_retrieval.py
```

The evaluator refuses a non-test database, uses the synthetic agreement, removes its isolated fixtures, and makes no OpenAI requests.

## Security verification

The existing cross-organisation, legacy quarantine, explicit document grant, collection grant and viewer denial tests remain green. The isolated synthetic agreement evaluation returned five chunks for the administrator and zero for the ungranted viewer. Mocked generation verifies that unauthorised content cannot enter context or citations.

## Controlled live retest — 8 December 2026

With explicit approval, the corrected citation validator was exercised using exactly one new paid synthetic extraction and one paid `/api/ask`. The upload returned `201`, verified evidence, classified the document as a contract and stored 10 chunks. Document persistence and semantic search passed.

The live response was:

> The total fixed agreement value is ZAR 38,000.00.

It included one genuine, accepted citation for the ZAR 38,000 total. It omitted the deposit, core-development, acceptance-testing and final-delivery milestones, so the grounded-answer acceptance check failed. The ungranted viewer received `404` for document detail and no matching search result. The uploaded document was deleted successfully.

No automatic retry was made. Read-only diagnosis then confirmed identical chunks were crowding the final-delivery evidence out of Top-K. Content deduplication and adjacent-chunk expansion were added and verified offline after the paid call.

## Final live acceptance retest — 8 December 2026

With separate explicit approval, the duplicate-aware correction was exercised using exactly one further paid synthetic extraction and one paid `/api/ask`. Authentication-only handshake retries made no OpenAI calls.

The upload returned `201`, verified evidence, classified the agreement as a contract, persisted structured extraction data and stored 10 chunks. The live answer correctly reported:

- total agreement value: ZAR 38,000.00;
- deposit: ZAR 10,000.00;
- core development: ZAR 9,000.00;
- acceptance testing: ZAR 9,000.00; and
- final delivery: ZAR 10,000.00.

Five genuine citations were accepted. Retrieved context contained six unique passages and included payment chunks 2, 3 and 4. Content deduplication selected a pre-existing byte-identical, authorised agreement as the canonical citation source; the new upload was independently verified for persistence and permissions. The ungranted viewer received `404` for the uploaded document and no uploaded-document search result. The test record was hard-deleted and post-delete access returned `404`.

Across Phase 4.2.1, two paid extraction requests and two paid `/api/ask` requests were made, each under separate explicit approval. No paid request was automatically retried.

## Operational acceptance matrix

| # | Requirement | Result | Status |
|---:|---|---|---|
| 1 | Clerk application | Dedicated development application reused; unrelated applications untouched. | PASS |
| 2 | Organisations | Active Blu I Tech membership required; no-organisation sessions denied. | PASS |
| 3 | Registration restrictions | Public sign-up, arbitrary organisation creation and domain auto-admission disabled. | PASS |
| 4 | Invitation onboarding | Invitation, acceptance, role assignment and removal behaviour verified. | PASS |
| 5 | Google authentication | Approved Google identity completed invitation, sign-in, dashboard access and sign-out. | PASS |
| 6 | Blu I Tech organisation | Correct existing organisation reused. | PASS |
| 7 | Organisation allowlist | Exact organisation enforced independently by FastAPI; wrong organisation denied. | PASS |
| 8 | Roles | Administrator, member and viewer policies verified live and offline. | PASS |
| 9 | JWT, origins and CORS | Origin-bound valid sessions accepted; missing, invalid and unauthorised sessions denied. | PASS |
| 10 | Environment configuration | Frontend/backend instance and organisation match; secrets remain server-side and ignored. | PASS |
| 11 | Database migration | Backup validated; Alembic revision `20261208_01`; data preserved. | PASS |
| 12 | Legacy assignment | Verified synthetic records assigned explicitly without content or embedding loss. | PASS |
| 13 | Live authentication, roles, retrieval and RAG | Correct five-part financial answer, five valid citations, viewer denial and cleanup verified. | PASS |

Phase 4.2 operational acceptance is **GO**. MFA remains recommended before production but was not a Phase 4.2 acceptance gate.
