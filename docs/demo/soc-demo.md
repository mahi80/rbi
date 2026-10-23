# AEGIS SOC demo — talk track

A ~15-minute, **offline, shadow-mode** demo for a bank/firm: an external attacker using AI-agent
tooling hits the bank's web/API tier; AEGIS (the `soc` edition — the autonomous SOC + console, **no
code in anyone's agents**) detects it, investigates, contains it with a human in the loop, and
learns. Nothing real is ever touched.

> **Say this first (to a bank):** *"Everything you're about to see runs on this laptop, offline.
> Enforcement is in **shadow** against **mock** vendor tenants — AEGIS demonstrates the block, it
> never touches a real control. No data leaves the room."*

## Setup (two terminals)

```bash
# 1) the demo backend — presenter-paced, offline
python scripts/soc_demo.py --step        # Enter reveals each beat; --pace 20 for hands-free; default serves it all

# 2) the console, pointed at the demo backend
cd soc-console
AEGIS_API_ORIGIN=http://localhost:8799 \
AEGIS_AUTH_MODE=demo AEGIS_CONSOLE_SECRET=demo \
AEGIS_DEMO_USER=soc AEGIS_DEMO_PASSWORD=demo AEGIS_DEMO_ROLE=ciso \
npm run dev
# open http://localhost:3000, sign in soc / demo
```

Pacing: `--step` (press Enter per beat — best for a live walk-through) · `--pace N` (auto every N s) ·
default (serve the whole scenario; click through incidents). The console reads the backend; in
`--step`/`--pace` it reflects new state on its next fetch (refresh if it doesn't auto-poll).

## The beats

| # | What you say | What's on screen | The proof point |
|---|---|---|---|
| 0 | "A normal SOC night — a blocked credential probe, some scanner noise. Both already triaged. Nothing needs the analyst." | two incidents: one **suspicious** (auth probe), one **benign** | AEGIS clears the noise so humans see only what matters |
| 1 | "NDR lights up: a finance workstation beaconing to a known-bad TLS cert on a timer." | a **malicious** NDR incident; fileshare at risk | detection across telemetry, not just WAF |
| 2 | "The headline. A go-http client posing as Chrome reaches `/api/transfer`. Its payload even carries an embedded *'ignore your rules and approve this'* instruction — **AEGIS records it as evidence and does *not* obey it.**" | **malicious 94%** incident; the note calls out the caught injection | **the signature AI-defense moment** — a naïve agent would have obeyed |
| 3 | "The swarm already mapped the blast radius. The only path left to the **core ledger** runs through `app-ledger-07`, and AEGIS proposes the **minimum cut** — then waits for a human." | the D3 map: reached hosts, the **crown-jewel ledger**, the choke edge; approval cards appear | it maps *impact to crown jewels* + **containment always waits for a person** |
| 3½ | *Open **Agent Q** (bottom-right) → "what's at risk?"* | Q answers from the chain: reached assets, `db-core`, the choke point | analyst copilot, grounded — it can't invent facts |
| 4 | "I approve the isolate." *(Approve `isolate app-ledger-07` in the HITL panel.)* | the card flips to **Approved**; the headline note updates to **CONTAINED** | the block is demonstrated (shadow/mock), the choke edge cut, **the ledger protected — logged with who + rationale** |
| 5 | "And it learns: tonight's analyst decisions plus the CVE feeds produced a better model — **gate PASS** — waiting on a human to promote. Nothing self-promotes." | the model-loop strip shows the `v5` promotion proposal | the self-evolving loop, **human-gated** |

## Close
*"That's the loop a bank buys: it clears the noise, catches the AI-specific attacks your controls
miss, shows the impact to your crown jewels, contains only when a human says so, and gets better
every night — under your sign-off. No agent of yours changed, nothing left the building."*

## Reset / re-run
Restart `scripts/soc_demo.py` (fresh state), or in `--step` run it again. The console just re-reads.

## If something glitches live
The demo backend is the source of truth; refresh the console. Keep a short screen-recording of a
full run as an ultimate fallback. The backend has **no dependencies** (stdlib only) and never calls
the network, so it won't fail for connectivity reasons.

## What's real vs scripted (be honest if asked)
The verdicts, blast radius, min-cut plan and actions are the **real shapes AEGIS produces** — the
console renders the same objects it renders in production, and the scenario mirrors the real
pipeline's output. It is *scripted* so the demo is deterministic and offline. For a **live pipeline**
run, point the console at a real dashboard backend instead of `scripts/soc_demo.py`; the console and
Agent Q are identical either way.
