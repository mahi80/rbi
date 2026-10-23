# AEGIS SOC Console (Next.js + D3)

A standalone command view for the AEGIS autonomous SOC. It renders the swarm's
**blast-radius map** (impacted endpoints, the agent fan-out, and the min-cut
**isolate plan**), the **human-in-the-loop** action queue (approve / reject with
rationale), and the **model-evolution** strip (retrain / promotion proposals).

It is a thin client over the existing ACP dashboard backend — it reads/writes the
same Postgres via the FastAPI endpoints already on `main`:

- `GET /api/soc/chains`, `GET /api/soc/chains/{id}` — evidence chains + blast radius
- `GET /api/approvals`, `POST /api/approvals/{id}/approve|reject` — HITL decisions
- `GET /api/soc/proposals`, `POST /api/soc/proposals/{id}/decide` — model/rule promotion

## Run

```bash
npm install
npm run dev          # http://localhost:3000 — uses bundled fixtures, no backend needed
```

Point it at a real backend:

```bash
AEGIS_API_ORIGIN=https://dashboard.acpgovernance.com npm run dev
```

| Env | Meaning |
|---|---|
| `AEGIS_API_ORIGIN` | Origin of the ACP dashboard FastAPI backend. Empty → bundled fixtures. |
| `NEXT_PUBLIC_AEGIS_USE_FIXTURES` | Force fixtures even when an origin is set (`1`). |
| `AEGIS_API_KEY` | Optional bearer for server-side reads of api-key-gated routes. |

Same-origin `/api/*` calls are proxied to `AEGIS_API_ORIGIN` (see `next.config.mjs`),
so the browser needs no CORS and no key in client code.

## Checks

```bash
npm run typecheck    # tsc --noEmit (the CI gate)
npm run build        # next build
npm run lint         # next lint (dev convenience)
```

## Design

Deep-navy command center; color is the verdict taxonomy (malicious / suspicious /
benign / uncertain) plus the swarm cyan and crown-jewel gold — not decoration.
IBM Plex Sans for UI, IBM Plex Mono for telemetry values. One orchestrated motion:
the swarm fan-out + blast reveal on select. `prefers-reduced-motion` respected.
