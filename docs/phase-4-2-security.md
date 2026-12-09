# Phase 4.2 security and operations

## Authentication architecture

```text
Browser -> Clerk session -> short-lived bearer token -> Next.js /api proxy
        -> FastAPI Clerk verification -> AuthContext(user, organisation, role)
        -> SQL authorization predicate -> retrieval / management service
```

Next.js protects workspace layouts server-side. FastAPI independently verifies every organisation-data request using the official Clerk backend SDK. Verification checks the token signature and issuer through Clerk, expiry/not-before, configured audience when present, authorised party (`azp`), session status, active organisation, and mapped organisation role. The backend accepts only bearer session tokens; it never accepts a browser-supplied user ID, organisation ID, or role as authority. The public health endpoint returns only `{"status":"healthy"}`.

The allowed organisation ID is fail-closed and configured independently in Next.js and FastAPI. Email domains are not authorization evidence.

## Manual Clerk dashboard checklist

These steps require a Clerk administrator and cannot be completed in source code:

1. Use the linked Clerk development application and keep Organisations enabled.
2. Under application restrictions, disable unrestricted public sign-up. Use organisation invitations/allowlisting for onboarding. Keep the sign-up route only for invited users completing an invitation.
3. Require an active organisation membership for the application. Do not enable automatic membership based only on a verified email domain.
4. Create the designated **Blu I Tech** organisation, copy its exact `org_…` ID, and set it as `CLERK_ALLOWED_ORGANIZATION_ID` in both local environments.
5. Keep Clerk's `org:admin` and `org:member` roles, and add a custom `org:viewer` role. Assign users deliberately. The application maps only these three exact role keys.
6. Configure Google as a social/enterprise connection. For non-development use, provide Blu I Tech's own Google OAuth credentials and approved redirect URIs. Google sign-in authenticates identity; the organisation invitation still grants access.
7. Invite initial administrators from the organisation Members page, then invite members/viewers with the intended role. Revoke membership in Clerk to stop future authenticated access.
8. Confirm session tokens include active organisation claims (`org_id`, `org_role`, and active session status). If using a custom JWT template, retain Clerk's standard session-token claims.
9. Set authorised origins to the exact local frontend origins. If `CLERK_JWT_AUDIENCE` is configured, configure the same audience in Clerk.
10. Keep secret keys in `backend/.env` and `frontend/.env.local` only. Publishable keys may use `NEXT_PUBLIC_`; secret keys must never do so.

After dashboard configuration, sign in as one administrator, one member, and one viewer and exercise the role matrix. The operational checks below include live Clerk sessions, an explicitly approved Google invitation, and one controlled paid OpenAI verification in addition to mocked regression coverage.

## Permission model

All checks are deny-by-default and require the same active organisation.

| Role | Organisation documents | Restricted documents | Upload | Manage documents | Collections and grants |
|---|---|---|---|---|---|
| Administrator | Read all | Read all | Yes | All workspace documents | Manage all; issue/revoke grants |
| Member | Read | Owner or explicit document/collection grant | Yes | Owned documents or explicit `manage` grant | Create/manage owned or `manage`-granted collections |
| Viewer | Read | Owner or explicit document/collection grant | No | No | Read explicitly granted collections only |

A restricted document is readable when the user is an administrator, its owner, has an explicit document grant, or has a grant to a collection containing it. An explicit `manage` document grant permits members to update/delete. Collection access never crosses organisations. There are no public documents and no negative grant override in this phase; removing every applicable grant restores denial.

Legacy documents have no organisation and therefore match no access predicate. The assignment script is explicit, dry-run-first, and never infers identity from filenames or email domains.

## Secure retrieval

Document access predicates are part of the SQL candidate query for document vectors, chunk vectors, and PostgreSQL full-text search. Only authorised candidates enter reciprocal-rank fusion, cross-encoder reranking, RAG context construction, structured generation, citation validation, extracted-information endpoints, or chunk/detail endpoints. Query-cache keys include user and organisation identity, and the cache is cleared when that identity changes.

Document content is serialized as source data for the RAG prompt and instructed not to override system rules. React renders extracted text as text and React Markdown disables raw HTML.

## API endpoints

`GET /api/health` is public. Every endpoint below requires a verified active Clerk organisation session:

- `POST /api/search`, `POST /api/ask`
- `POST /api/documents/upload`
- `GET /api/documents`, `GET /api/documents/stats`
- `GET|PATCH|DELETE /api/documents/{id}`
- `GET /api/documents/{id}/text|chunks|extraction`
- `GET|PUT /api/documents/{id}/grants`, `DELETE /api/documents/{id}/grants/{user_id}`
- `GET|POST /api/collections`, `PATCH|DELETE /api/collections/{id}`
- `PUT|DELETE /api/collections/{id}/documents/{document_id}`
- `GET|PUT /api/collections/{id}/grants`, `DELETE /api/collections/{id}/grants/{user_id}`
- `GET /api/settings/workspace`

Document listing supports page/page-size, text query, category, processing status, review status, visibility, and controlled sorting.

## Database and retention

Alembic revision `20261208_00` records the legacy three-table baseline without deleting existing tables. Revision `20261208_01` adds organisations, local Clerk references, memberships, ownership, metadata/status timestamps, collections, grants, and audit records. It leaves existing document/chunk/intelligence rows intact and unassigned.

Document deletion is currently a hard delete: the document, chunks, extraction record, collection membership, and document grants are removed through foreign-key cascades so no searchable orphan remains. The associated audit event is retained without document content, filename, title, tokens, or keys. Audit records retain actor, organisation, operation, resource identifier, timestamp, changed-field names/counts, and grant subjects. No automatic retention expiry is implemented in Phase 4.2.

## Known limitations

- Upload extraction is synchronous. Phase 4.2.1 corrected citation validation, diagnostics and duplicate-context retrieval, and the final controlled live retest passed.
- Membership lifecycle is authoritative in Clerk. The local membership reference is synchronised from verified claims; there is no application membership editor.
- There is no audit-log UI, original-file download, background processing queue, Redis, R2, or public deployment.
- Authentication and authorization reduce risk but do not by themselves make this a production-secure deployment.

## Operational verification — 8 December 2026

### Clerk and onboarding

- Reused the dedicated `bluknowledge-frontend` development application. Frontend and backend keys were checked programmatically to ensure they reference the same instance without printing their values.
- Enabled Organisations, required organisation selection, disabled unrestricted sign-up and end-user organisation creation, and left verified-domain auto-admission disabled.
- Reused the `Blu I Tech` organisation and configured its exact identifier in both local environments. The reusable application code contains no environment-specific organisation identifier.
- Verified the trusted membership roles `org:admin`, `org:member`, and `org:viewer` with one controlled development identity per role.
- Verified a controlled viewer invitation end to end. Before acceptance, the session had no organisation claim and BluKnowledge returned `403`; the invitation link was then accepted, the intended viewer role appeared in the new session, and BluKnowledge returned `200`.
- Verified removal and restoration of the controlled viewer membership. Removal prevented issuance of a new organisation session. Clerk session JWTs already issued before removal remained usable for their short lifetime, so removal is not an instantaneous revocation mechanism for a bearer token already in circulation.
- Google authentication is enabled. With explicit approval, `philane@bluitech.co.za` was invited to `Blu I Tech` as `org:viewer`, accepted the invitation through Google, reached the local dashboard with the correct active organisation and viewer membership, and signed out successfully. The invitation-only restriction remained enabled throughout.

### Live authentication and authorisation

- Clerk currently emits version 2 session tokens with compact organisation data in the `o` claim. The backend now accepts both the legacy `org_id`/`org_role` claims and the version 2 `o.id`/`o.rol` form while preserving the exact organisation allowlist and role map.
- Live origin-bound Clerk sessions were exercised against FastAPI for administrator, member, viewer, wrong-organisation, pending-invitation, missing-token, and invalid-token states.
- Administrator, member, and viewer role policies were verified with organisation-wide, restricted, explicit-document-grant, and collection-grant fixtures. Wrong-organisation and ungranted resources were denied, and temporary grants and collections were removed after the checks.
- The retrieval security suite verifies that document and chunk candidates are filtered before vector search, keyword search, reciprocal-rank fusion, reranking, RAG context construction, and citation generation. These regression tests use a mocked language-model boundary; the separate controlled live result is recorded below.

### Controlled live document and AI verification

- Used the synthetic `AGR-DEMO-001` agreement only. One restricted PDF upload was made with the live configured OpenAI extraction path; no real customer data was used.
- The upload returned `201`, classified the document as a contract, verified the supplied evidence, persisted the extracted text and structured data, and stored 10 chunks.
- Authenticated semantic search returned five results and found the synthetic agreement. The subsequent single `/api/ask` request retrieved five sources including the uploaded document and returned `200`.
- The grounded-answer acceptance check failed: the response contained zero citations and did not contain the requested total fee and milestone amounts. No second paid question was issued.
- The verifier stopped at that assertion before exercising the viewer against this exact uploaded record. The broader live role matrix independently verified that ungranted viewers cannot read or retrieve restricted documents, but the per-upload viewer check remains unobserved.
- The synthetic document was hard-deleted in cleanup. Final integrity confirmed no remaining synthetic test document or chunks, and no temporary collections or grants.

### Database migration and legacy assignment

- Confirmed the target as the local `bluknowledge` PostgreSQL 17 development database.
- Created and catalog-validated a custom-format pre-migration backup at `/tmp/bluknowledge-pre-phase42-20261208.dump`.
- Reviewed and applied additive Alembic revisions through `20261208_01` without resetting, truncating, or recreating the database.
- Verified the 12 legacy documents as controlled synthetic learning records, previewed the assignment, and assigned only those records to the authorised organisation and administrator identity.
- Post-operation integrity: 12 documents, 30 chunks, 2 intelligence records, four active local membership references, zero unassigned documents, zero orphan chunks, zero orphan intelligence rows, zero temporary collections or grants, and 384 dimensions for every stored chunk embedding.

### Regression and local runtime

- Backend: 23 tests passed against the isolated `bluknowledge_phase42_test` database.
- Frontend: 7 tests passed; TypeScript, ESLint, and the Next.js production build passed.
- Responsive browser smoke passed for the protected redirect, invitation-only sign-in state, unauthorised state, and the 375-pixel mobile layout. Redacted screenshots are stored in `frontend/artifacts/phase-4-2-sign-in-desktop.png` and `frontend/artifacts/phase-4-2-sign-in-mobile.png`.
- Run Next.js with `--hostname localhost` (or its default host), not `--hostname 127.0.0.1`. Next.js 16.5.1 normalises the proxy URL to `localhost` while retaining the explicit `127.0.0.1` server origin, which causes a self-proxy loop. With a local-only `localhost` binding, `/dashboard` returns the expected `307` redirect to `/sign-in`.

### Remaining acceptance items

- Phase 4.2.1 final live acceptance is green: the total and four milestone relationships were correct, five genuine citations were accepted, viewer denial passed and cleanup completed.
- Clerk's security audit still reports a multi-factor-authentication gap. MFA is recommended before production use but was not a Phase 4.2 acceptance requirement.
