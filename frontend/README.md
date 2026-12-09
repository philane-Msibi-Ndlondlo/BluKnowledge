# BluKnowledge frontend

Next.js App Router workspace for the local authenticated BluKnowledge API. Clerk protects the workspace layout, manages user/organisation/profile flows, and supplies bearer tokens for the same-origin `/api/*` proxy. The backend remains the authorization authority.

See the [project README](../README.md), [Phase 4.2 security guide](../docs/phase-4-2-security.md), and [Phase 4.3 processing guide](../docs/phase-4-3-background-processing.md) for setup, Clerk configuration, job states, private downloads, and worker operations.

## Checks

```bash
npm test
npm run typecheck
npm run lint
npm run build
CHROME_PATH=/path/to/chrome npm run smoke:ui
```

The smoke test intentionally verifies the signed-out protected-route redirect and invitation-only/unauthorised states. It does not add an authentication bypass. Live signed-in role testing requires configured Clerk users and organisations.
