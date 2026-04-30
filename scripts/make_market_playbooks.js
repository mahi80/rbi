/**
 * Generate per-market AEGIS / ACP operator playbooks (Word .docx) into
 *   markets/india/operator-playbook-india.docx
 *   markets/us/operator-playbook-us.docx
 *   markets/eu/operator-playbook-eu.docx
 *   markets/uk/operator-playbook-uk.docx
 *
 * Run from repo root:
 *   node scripts/make_market_playbooks.js
 *
 * Requires: `npm install -g docx` (docx-js).
 */

const fs = require('fs');
const path = require('path');
const {
  Document, Packer, Paragraph, TextRun, Table, TableRow, TableCell,
  AlignmentType, HeadingLevel, LevelFormat, BorderStyle, WidthType,
  ShadingType, ExternalHyperlink, PageBreak, Footer, Header, PageNumber,
} = require('docx');

// ── helpers ───────────────────────────────────────────────────────────────
const SLATE = '#0f172a';
const MUTED = '#475569';
const ACCENT = '#6366f1';
const RULE = { style: BorderStyle.SINGLE, size: 1, color: 'D1D5DB' };
const RULE_BORDERS = { top: RULE, bottom: RULE, left: RULE, right: RULE };

function p(text, opts = {}) {
  return new Paragraph({
    children: [new TextRun({ text, ...opts })],
    spacing: { before: 60, after: 60 },
  });
}
function h1(text) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_1,
    children: [new TextRun(text)],
  });
}
function h2(text) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_2,
    children: [new TextRun(text)],
  });
}
function h3(text) {
  return new Paragraph({
    heading: HeadingLevel.HEADING_3,
    children: [new TextRun(text)],
  });
}
function bullet(text, level = 0) {
  return new Paragraph({
    numbering: { reference: 'bullets', level },
    children: typeof text === 'string'
      ? [new TextRun(text)]
      : text,
  });
}
function num(text, level = 0) {
  return new Paragraph({
    numbering: { reference: 'numbers', level },
    children: typeof text === 'string' ? [new TextRun(text)] : text,
  });
}
function code(text) {
  return new Paragraph({
    spacing: { before: 80, after: 80 },
    shading: { fill: 'F1F5F9', type: ShadingType.CLEAR },
    border: { left: { style: BorderStyle.SINGLE, size: 12, color: ACCENT.replace('#','') } },
    children: [new TextRun({ text, font: 'Consolas', size: 20 })],
  });
}
function pageBreak() {
  return new Paragraph({ children: [new PageBreak()] });
}

function tbl(headers, rows, widths) {
  const totalWidth = 9360; // US-Letter content width
  const col = widths || headers.map(() => Math.floor(totalWidth / headers.length));
  // adjust last col to absorb rounding
  const sum = col.reduce((a, b) => a + b, 0);
  if (sum !== totalWidth) col[col.length - 1] += (totalWidth - sum);

  const headerRow = new TableRow({
    tableHeader: true,
    children: headers.map((h, i) => new TableCell({
      borders: RULE_BORDERS,
      width: { size: col[i], type: WidthType.DXA },
      shading: { fill: 'E0E7FF', type: ShadingType.CLEAR },
      margins: { top: 80, bottom: 80, left: 120, right: 120 },
      children: [new Paragraph({
        children: [new TextRun({ text: h, bold: true, size: 20 })],
      })],
    })),
  });
  const bodyRows = rows.map((r) => new TableRow({
    children: r.map((cellText, i) => new TableCell({
      borders: RULE_BORDERS,
      width: { size: col[i], type: WidthType.DXA },
      margins: { top: 70, bottom: 70, left: 120, right: 120 },
      children: [new Paragraph({
        children: [new TextRun({ text: cellText, size: 20 })],
      })],
    })),
  }));
  return new Table({
    width: { size: totalWidth, type: WidthType.DXA },
    columnWidths: col,
    rows: [headerRow, ...bodyRows],
  });
}

// ── shared content (market-aware) ─────────────────────────────────────────

function coverPage(market) {
  return [
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { before: 2400, after: 240 },
      children: [new TextRun({ text: 'AEGIS · ACP Governance Platform', size: 28, color: ACCENT.replace('#',''), bold: true, characterSpacing: 60 })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { before: 120, after: 480 },
      children: [new TextRun({ text: `Operator Playbook — ${market.label}`, size: 56, bold: true })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { before: 120, after: 80 },
      children: [new TextRun({ text: market.tagline, italics: true, size: 24, color: MUTED.replace('#','') })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { before: 1200, after: 80 },
      children: [new TextRun({ text: `Frameworks: ${market.frameworks.join(' · ')}`, size: 22 })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      children: [new TextRun({ text: `Jurisdiction code: ${market.juris}`, size: 22, color: MUTED.replace('#','') })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { before: 480, after: 80 },
      children: [new TextRun({ text: 'Live dashboard:', size: 22, color: MUTED.replace('#','') })],
    }),
    new Paragraph({
      alignment: AlignmentType.CENTER,
      children: [new ExternalHyperlink({
        link: 'https://dashboard.acpgovernance.com',
        children: [new TextRun({ text: 'dashboard.acpgovernance.com', size: 22, color: ACCENT.replace('#',''), underline: {} })],
      })],
    }),
    pageBreak(),
  ];
}

function sectionOrientation(market) {
  return [
    h1('1. Quick orientation'),
    p(`AEGIS is an additive governance layer. You install it, register your agent (no code rewrite), and 36 Q-controls run around every tool call your agent makes. The dashboard at dashboard.acpgovernance.com is where operators live; the SDK is what gets shipped with the agent.`),
    p(`This playbook walks an operator in the ${market.label} market through every step from license activation through ongoing monitoring. Tailored for ${market.juris} jurisdiction with ${market.frameworks.join(', ')} frameworks pre-mapped.`),
  ];
}

function sectionLicense() {
  return [
    h1('2. License activation'),
    p('Path: /license (sidebar → ADMINISTRATION → License).'),
    h3('Tiers'),
    bullet('PRO Embedded (default) — 50 agents, 36 controls. Key bundled with the dashboard, no upload needed.'),
    bullet('Enterprise — up to 10,000 agents. RSA-4096 signed key from license.acpgovernance.com (AWS EC2 34.233.166.175). Paste on /license to upgrade.'),
    h3('Capacity gate'),
    p('Registering an agent that exceeds the tier limit returns 423 Locked. Operator must upgrade or release a slot.'),
    h3('Verify activation'),
    code('curl -sS $ACP_DASHBOARD_URL/health\n# expect: {"status":"healthy", "agents": <count>, ...}'),
  ];
}

function sectionOrgSetup(market) {
  return [
    h1('3. Organization setup'),
    p('Path: /organization. This is where jurisdiction and framework selection drive every downstream control.'),
    h3('Required fields'),
    num('Org name + SSO domains (Google Workspace or Microsoft Entra ID).'),
    num(`Jurisdiction: ${market.juris}${market.subRegions ? ' (with sub-regions: ' + market.subRegions.join(', ') + ')' : ''}.`),
    num(`Frameworks to enable: ${market.frameworks.join(', ')}.`),
    num('Default residency boundary (where agent state and traces are persisted).'),
    h3('Why this matters'),
    p(`Sacred-set computation happens here. For ${market.label}, the sacred set defaults to: ${market.sacredSet.join(' + ')}. These cannot be toggled off at the agent level. Q14, Q25, and Q29 are universally sacred; the rest are jurisdiction-driven.`),
  ];
}

function sectionAiPolicy(market) {
  return [
    h1('4. AI Policy (Board-level, hard prerequisite)'),
    p('Path: /ai-policy. Since v59.1, the onboarding endpoint hard-blocks agent registration until at least one AI Policy exists. Q\'s onboarding advisor returns NO_POLICY_EXISTS BLOCK with no policy on file.'),
    h3('Who signs off'),
    bullet('CISO + Board-level approval recorded in the policy doc.'),
    bullet(market.policyOwner),
    h3('What it must cover'),
    bullet('Tier ladder (TIER_1 read / TIER_2 supervised / TIER_3 autonomous) and which BUs may use each.'),
    bullet('Sacred control set (defaults shown above; Board may add to but not remove from).'),
    bullet('Escalation matrix (who Q27 pages on CRITICAL/HIGH events).'),
    bullet(`Data residency: agents handling ${market.juris} data must process and store in ${market.residency}.`),
    bullet(`Retention: default ${market.retentionDays} days for trace data, ${market.retentionDays * 3} days for audit log (immutable).`),
    h3('Triggers'),
    p('Creates a Q1 OrgPolicy entry that all agents inherit unless explicitly overridden at agent level (with audit-trail).'),
  ];
}

function sectionBuSetup() {
  return [
    h1('5. Business Unit setup'),
    p('Path: /organization → BU section.'),
    h3('Per-BU configuration'),
    bullet('Jurisdiction (can override org default — useful for global subsidiaries).'),
    bullet('Risk profile (financial / non-financial / public-facing / internal).'),
    bullet('BU-specific sacred controls (added to the org default, never subtracted).'),
    bullet('Cost cap (cascades to every agent in the BU).'),
    bullet('Contact owners (paged via Q27 on incidents).'),
    h3('Why BU matters'),
    p('BU is the unit of cost accounting, audit reports, and Q18 Multi-Tenancy isolation. Two agents in different BUs cannot read each other\'s memory or audit_log entries even if they share an org.'),
  ];
}

function sectionCost() {
  return [
    h1('6. Cost configuration'),
    p('Two layers, both Q11-enforced.'),
    h3('Org-level monthly cap'),
    p('Path: /policies → Global Policies → Cost. Org-wide monthly budget; alerts at 80% via Q27.'),
    h3('BU-level cap'),
    p('Path: /organization → BU edit → Cost. Cascades to every agent in the BU.'),
    h3('Per-agent override'),
    p('Path: /agents/{id}/monitor → Budget tab. Agent throws BudgetExceeded when hit; Q27 escalates.'),
    h3('Cost overhead by control class'),
    bullet('Zero extra LLM cost: Q1, Q5, Q9, Q11, Q16, Q18, Q21, Q22, Q26, Q30, Q33, Q34, Q35 (pure policy/routing/counting).'),
    bullet('One extra LLM call per request: Q2 (LLM rules), Q28 (hallucination), Q29 (injection firewall), Q14 (fairness probes).'),
    bullet('Batch / offline cost: Q10 (drift), Q23 (red team), Q17 (A/B).'),
  ];
}

function sectionOnboarding(market) {
  return [
    h1('7. Onboarding an agent — three paths'),
    p('All three paths land an agent on /agents with status, tier, BU, controls list, heartbeat, cost, traces. Pick the path that matches your codebase posture.'),
    h2('Path A — 4-step manual wizard'),
    p('Path: /onboard. Fastest for the first agent.'),
    num('Identity — agent name, BU, process name. Q\'s advisor (E001-E006 rules) fires the moment BU + process_name resolve to a high-risk pattern.'),
    num(`Risk class — Q auto-suggests ${market.riskClassFramework} tier. Operator confirms or overrides.`),
    num(`Controls coverage — pre-checked based on risk class. ${market.label} sacred controls are locked ON: ${market.sacredSet.join(', ')}.`),
    num('Cost + tier — budget cap, autonomy tier (TIER_1 read / TIER_2 supervised / TIER_3 autonomous), heartbeat URL.'),
    p('On submit: agent gets API key + ID, paused until first heartbeat. Agent calls POST /api/agents/{id}/heartbeat from inside its runtime.'),

    h2('Path B — Git repo URL'),
    p('Path: /onboard → "From Git" tab. Best for repos already on GitHub.'),
    bullet('Paste the GitHub URL. AEGIS clones the repo (read-only token).'),
    bullet('Static probe scan — 29 path patterns checked.'),
    bullet('Framework auto-detect — 11 runtimes recognised (LangGraph, CrewAI, MCP, A2A, Bedrock AgentCore, Databricks Mosaic, Copilot Studio, OpenAI Agents, MS Agent Framework, Azure Agent, generic).'),
    bullet('Sandbox-verify — boots the candidate ACP-wired image in an isolated container; runs 30 governance probes.'),
    bullet('Opens a PR back to your repo with the govern() wiring + import diff.'),
    bullet('You merge → next deploy ships ACP-wired → first heartbeat → LIVE.'),
    p('Status flow: SANDBOX_VERIFYING → PR_OPEN → (you merge) → PATCH_READY → first heartbeat → LIVE.'),

    h2('Path C — Zip upload (no GitHub required)'),
    p('Path: /onboard → "Upload Zip" tab. For air-gapped customers or repos not on GitHub.'),
    bullet('Drop your repo zip. POST /api/onboarding/upload returns an onboarding_id.'),
    bullet('Same sandbox-verify-then-PR pipeline runs.'),
    bullet('Instead of a GitHub PR, AEGIS produces a patch bundle: GET /api/onboarding/{id}/patch-bundle (tarball).'),
    bullet('Apply the bundle locally → call POST /api/onboarding/{id}/mark-applied → first heartbeat → LIVE.'),
    code('# pipeline status (poll every 5s)\ncurl -sS $ACP_DASHBOARD_URL/api/onboarding/{id}/pipeline-status'),
  ];
}

function sectionMarketConfig(market) {
  const rows = [
    ['Jurisdiction code', market.juris],
    ['Frameworks enabled', market.frameworks.join(', ')],
    ['Always-on controls', market.alwaysOn.join(', ')],
    ['Sacred set', market.sacredSet.join(' + ')],
    ['Hard prereqs before agent goes LIVE', market.hardPrereqs.join('; ')],
    ['Currency for risk quantification', market.currency],
    ['Data residency boundary', market.residency],
    ['Default trace retention', `${market.retentionDays} days`],
  ];
  return [
    h1(`8. ${market.label} configuration`),
    p(market.contextLine),
    tbl(['Setting', 'Value'], rows, [3000, 6360]),
    h3('Onboarding gates that fire for this jurisdiction'),
    ...market.gates.map((g) => bullet(g)),
    h3('Reports specific to this market'),
    ...market.reports.map((r) => bullet(r)),
  ];
}

function sectionControls() {
  const controls = [
    ['Q1', 'Loop Guard', 'Safety', 'Iteration caps, circuit breakers, dead-man switch.'],
    ['Q2', 'Policy Engine', 'Safety', 'Business rules enforced in code (regex + intent compiled at onboarding).'],
    ['Q3', 'Versioning', 'Operations', 'Prompt registry, shadow deploy, rollback.'],
    ['Q4', 'Tracing', 'Observability', 'Full trace capture, deterministic replay.'],
    ['Q5', 'Saga / HITL', 'Reliability', 'Partial failure handling, TIER_2 approval gate.'],
    ['Q6', 'Autonomy Tiers', 'Access', 'TIER_1 / TIER_2 / TIER_3 routing.'],
    ['Q7', 'Decision Quality', 'Metrics', 'Business-impact + override-rate scoring.'],
    ['Q8', 'Data Security', 'Security', 'Zero credential injection, PII detect, BU isolation.'],
    ['Q9', 'Determinism', 'Safety', 'Code for safety, LLM for analytics — no overlap.'],
    ['Q10', 'Drift Detection', 'Observability', 'Model-mismatch + output distribution monitor.'],
    ['Q11', 'Cost', 'Operations', 'Per-request and per-agent budget enforcement.'],
    ['Q12', 'Human Feedback', 'Metrics', 'Override review loop, RLHF feedback.'],
    ['Q13', 'Compliance', 'Compliance', 'Framework mapping + audit-ready evidence.'],
    ['Q14', 'Fairness', 'Compliance', 'Bias detection + 4/5ths-rule disparate-impact (sacred for financial BUs).'],
    ['Q15', 'Explainability', 'Compliance', 'Decision rationale + counterfactuals.'],
    ['Q16', 'Dependencies', 'Operations', 'SBOM + vuln scan of agent deps.'],
    ['Q17', 'A/B Experiment', 'Operations', 'Shadow rollout, experiment tracking.'],
    ['Q18', 'Multi-Tenancy', 'Security', 'Per-BU / per-customer isolation.'],
    ['Q19', 'User Consent', 'Compliance', 'Consent capture + purpose-limitation.'],
    ['Q20', 'Agent Auth', 'Security', 'mTLS + per-agent API-key rotation.'],
    ['Q21', 'Disaster Recovery', 'Reliability', 'Checkpoints, failover, RTO/RPO.'],
    ['Q22', 'SLA Monitor', 'Metrics', 'Latency, error budgets, paging.'],
    ['Q23', 'Red Team', 'Security', 'Adversarial probe suite + regression.'],
    ['Q24', 'Orchestration', 'Operations', 'Multi-agent coordination, planner hand-off.'],
    ['Q25', 'PII / DLP', 'Security', 'Multi-jurisdiction PII detect / redact / block (sacred).'],
    ['Q26', 'Data Residency', 'Compliance', 'Jurisdictional boundaries enforced.'],
    ['Q27', 'Incident Escalation', 'Operations', 'Severity-based paging (Slack/Teams/SMTP).'],
    ['Q28', 'Hallucination', 'Safety', 'Grounded-output verification (sacred).'],
    ['Q29', 'Injection Firewall', 'Security', 'Prompt + secondary injection detect (sacred).'],
    ['Q30', 'Tool Permissions', 'Access', 'Per-agent allow/deny + MCP destructiveHint.'],
    ['Q31', 'Memory Governance', 'Compliance', 'Retention + GDPR/DPDPA right-to-erasure.'],
    ['Q32', 'AI Provenance', 'Compliance', 'Watermarking + chain-of-custody (EU AI Act Art. 50).'],
    ['Q33', 'Rate Limiter', 'Operations', 'Per-agent / per-tool rate + burst detect.'],
    ['Q34', 'Confidentiality', 'Security', 'Classification + classified→external block.'],
    ['Q35', 'Data Flow', 'Compliance', 'Cross-BU + cross-border tracking.'],
    ['Q36', 'MCP Server Trust', 'Security', 'TOFU pin + manifest-drift detect.'],
  ];
  return [
    h1('9. The 36 Q-controls — quick reference'),
    p('Toggle any non-sacred control: POST /api/agents/{id}/controls/Q{n}/toggle with {"enabled": false}. Sacred-set members refuse to toggle.'),
    tbl(['ID', 'Name', 'Category', 'What it does'], controls, [800, 2200, 1700, 4660]),
    h3('Plus: ACPSwarm — fleet of 200+ agents under one budget'),
    p('When you operate >1 agent, ACPSwarm wraps them with global controls per-agent guards can\'t enforce: shared cost budget, cross-agent loop detection, concurrency cap, rate limit. 5 modes (PARALLEL, PIPELINE, FAN_OUT, FAN_IN, MESH). Cascade ops: pause_all / stop_all / kill_all from the Governance Map.'),
  ];
}

function sectionMonitoring() {
  const rows = [
    ['Overview', '/', 'Top-line counts, freshest alerts, today\'s cost.'],
    ['Governance Map', '/governance-map', 'Topology of agents + sub-agents + tool calls. Live pause/stop/kill from any node. Use for swarms.'],
    ['Controls dashboard', '/controls', 'Firing-rate per Q-control across the org.'],
    ['Audit log', '/audit', 'Every governance event (control fired, override, pause, license change). Read-only, append-only.'],
    ['Traces', '/traces', 'Per-call replay. Search by agent_id, tool, time range.'],
    ['Cost Center', '/cost', 'Per-agent / per-BU cost burn. Budget vs actuals.'],
    ['Drift Monitor', '/drift', 'Q10 model-mismatch + output distribution snapshots. Retraining triggers.'],
    ['Compliance', '/compliance', 'Conformance state per framework.'],
    ['Red Team', '/redteam', 'Q23 adversarial probe suite + regression tracking.'],
    ['Approvals', '/approvals', 'TIER_2 actions Q5 is holding. Bulk approve safe items.'],
    ['Review Queue', '/review', 'Per-trace review with full audit context.'],
    ['AI Registry', '/ai-registry', 'All 36 controls with config knobs + impact examples.'],
    ['Mascot Q (Chat)', 'bottom-right', 'Plain-language Q&A grounded on ai_guide.md.'],
    ['Mascot Q (Guide)', 'bottom-right → Guide tab', 'Walks through any chapter; "Done — Next: X" auto-advances onboarding.'],
    ['Mascot Q (Watch)', 'bottom-right → Watch tab', 'Mythos rogue scanner — pops alerts as Q-controls fire.'],
    ['Live deploys', 'monitor.acpgovernance.com', 'Grafana + Langfuse + Prometheus dashboards.'],
  ];
  return [
    h1('10. Monitoring stack — what to watch and where'),
    p('Operators live across these surfaces. Each one shows a different cut of the same governance plane.'),
    tbl(['Surface', 'Path', 'What it shows'], rows, [2400, 2700, 4260]),
  ];
}

function sectionCyber(market) {
  const cyberRows = [
    ['Cyber Risk Dashboard', '/cyber-risk', `Hourly score (0–100, lower is better) + ${market.currency} loss-quantification. Per-agent component breakdown (data, model, supply-chain, runtime).`],
    ['Attack Surface', '/cyber-risk/attack-surface', 'Inventory of every agent, tool, MCP server, and external endpoint. Discovery live; "shadow assets" (unregistered tools) called out in red.'],
    ['Threat Detections', '/cyber-risk/threat-detections', '10 detector classes (jailbreak, injection, exfil, hallucination cascade, infinite loop, credential disclosure, model swap, supply-chain CVE, MCP drift, rogue scanner). Per-detection severity + agent impact.'],
    ['IR Playbooks', '/cyber-risk/playbooks', 'Step-by-step incident response runbooks per detection class. Maps to NIST SP 800-61. One-click "execute" with audit trail.'],
    ['AI Threat Intel', '/cyber-risk/threat-intel', 'Curated feed of CVEs + advisories specific to AI runtimes (LangChain, LiteLLM, GPT-Researcher, OWASP-LLM-05, ProtectAI-HF, HiddenLayer-MCP). Sortable by severity within date.'],
    ['Risk Quantification', '/cyber-risk/quantification', `Expected annualised loss in ${market.currency}. FAIR model (Factor Analysis of Information Risk). Used for board reporting and insurance.`],
    ['VulnOps', '/vulnops', 'Continuous vulnerability scan of agent dependencies. Backed by mahi80/antivirus repo + GitHub Advisory DB. Q16 fires on each scan.'],
    ['MCP Server Trust', '/mcp-trust', 'Q36 fingerprint pinning + manifest drift detection. New MCP server connection = TOFU prompt; subsequent drift = block + audit.'],
    ['Threat Impact Detector', 'background', `Cross-references every non-test agent against the threat-intel library hourly. On match: writes deduped HIGH/CRITICAL MascotAlert. With ACP_THREAT_AUTO_PAUSE=1, auto-pauses the impacted agent (heartbeat returns 423 Locked until operator unpauses with rationale).`],
    ['Mythos Rogue Scanner', 'mascot Watch tab', '30s polling. Surfaces relaxation opportunities, unusual cost burn, late heartbeats, license-cap warnings — narrated by local Ollama (gemma3:4b) with Groq fallback.'],
  ];
  return [
    h1('11. Cyber modules — full stack'),
    p('AEGIS\'s cyber surface treats AI agents as first-class assets in the threat model. The modules below run continuously and feed back into the per-agent risk score.'),
    tbl(['Module', 'Path', 'What it does'], cyberRows, [2200, 2400, 4760]),

    h2('Cyber Risk score components (per agent, per hour)'),
    bullet('Data risk — sensitivity of inputs, residency violations, unredacted PII flow.'),
    bullet('Model risk — drift score, hallucination rate, fairness disparate impact.'),
    bullet('Supply-chain risk — open CVEs in deps, MCP drift, unsigned model artefacts.'),
    bullet('Runtime risk — injection attempts blocked vs unblocked, rate-limit breaches, kill-switch activations.'),
    p(`Score is ${market.scoreThreshold} or below = green; ${market.scoreThreshold + 1}–60 = amber (alert); above 60 = red (page CISO via Q27).`),

    h2('Auto-pause flow (ACP_THREAT_AUTO_PAUSE=1)'),
    num('Threat-impact detector finds CVE match on a running agent (e.g., LangChain agent + LANGCHAIN-2024-EXEC).'),
    num('Writes MascotAlert with severity (HIGH or CRITICAL).'),
    num('Sets agents.paused_at + paused_reason + paused_by (= "threat_impact_auto").'),
    num('Agent\'s next heartbeat returns 423 Locked. SDK suspends LLM calls.'),
    num('Operator reviews on /agents/{id}/monitor → Unpause modal with rationale-required field.'),
    num('Unpause writes audit row THREAT_IMPACT_UNPAUSE with operator email + rationale.'),

    h2('Prometheus metrics (cyber-relevant)'),
    bullet('acp_threat_impact_matches_total{severity}'),
    bullet('acp_threat_impact_alerts_written_total{severity}'),
    bullet('acp_threat_impact_paused_total'),
    bullet('acp_threat_impact_unpaused_total{actor_role}'),
    bullet('acp_agents_paused (gauge)'),
    bullet('acp_threat_impact_last_scan_duration_seconds (gauge)'),
  ];
}

function sectionReports(market) {
  return [
    h1('12. Reports & compliance pack'),
    p('All reports also fetchable via Q chat: ask Q "audit report as CSV" or "vuln report for agent X".'),
    h3(`${market.label}-specific reports`),
    ...market.reports.map((r) => bullet(r)),
    h3('Universal reports'),
    bullet('Audit log CSV — every governance event over a date range.'),
    bullet('Per-agent vuln PDF — Q16 dependency scan + CVE list.'),
    bullet('Cost breakdown CSV — per-BU, per-agent, per-tool spend.'),
    bullet('Trace export — per-agent JSON or Parquet.'),
    h3('Pack export endpoint'),
    code('curl -sS -X POST $ACP_DASHBOARD_URL/api/reports/generate \\\n  -H "X-API-Key: $ACP_API_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d \'{"type":"<report_type>","agent_id":"<id>","range":"30d"}\' \\\n  -o report.zip'),
  ];
}

function sectionLifecycle() {
  return [
    h1('13. Lifecycle ops'),
    h3('Pause one agent'),
    p('Path: /agents/{id}/monitor → red Pause banner. Or POST /api/agents/{id}/pause with rationale.'),
    h3('Cascade-pause a swarm'),
    p('SDK: swarm.pause_all(reason). UI: Governance Map → right-click swarm group → Pause All.'),
    h3('Override / kill / re-tier'),
    p('Same monitor page. Audit-trail row written for each.'),
    h3('Auto-pause (cyber threat-impact)'),
    p('Since v59.5: when threat-impact detector matches an active CVE/MCP advisory to a running agent, agent is auto-paused (env flag ACP_THREAT_AUTO_PAUSE=1). Heartbeat returns 423 Locked until operator unpauses with rationale.'),
    h3('Heartbeat'),
    p('Agent sends POST /api/agents/{id}/heartbeat every 10s outbound HTTPS. No VPN/peering. 423 = paused, 200 = green.'),
    code('# Manual unpause (after reviewing rationale)\ncurl -X POST $ACP_DASHBOARD_URL/api/agents/{id}/unpause \\\n  -H "X-API-Key: $ACP_API_KEY" \\\n  -H "Content-Type: application/json" \\\n  -d \'{"rationale":"CVE patched in v1.41.3, fingerprint re-pinned."}\''),
  ];
}

function sectionFirstDay(market) {
  return [
    h1('14. Recommended first-day flow'),
    num('Open /license — confirm tier (PRO Embedded or Enterprise).'),
    num(`Open /organization — set jurisdiction (${market.juris}) and tick frameworks: ${market.frameworks.join(', ')}.`),
    num('Open /ai-policy — Board approves the policy doc (or paste from template).'),
    num('In /organization → BU — create one BU with realistic cost cap.'),
    num('Open /onboard — register one test agent via the wizard. TIER_1, low budget.'),
    num('Wait for first heartbeat. /agents shows green.'),
    num('Open /simulation — run an Approved scenario for the test agent. Watch every control fire.'),
    num(`Open ${market.firstDayReport} — generate a sample pack, confirm it downloads.`),
    num('Open mascot Q → ask "what\'s my exposure?" and "which agent has worst cyber risk?"'),
    num('Once happy, repeat #5 with the real production agent at TIER_2 + real budget.'),
  ];
}

// ── markets ───────────────────────────────────────────────────────────────

const MARKETS = {
  india: {
    label: 'India',
    juris: 'IN',
    tagline: 'RBI FREE-AI · DPDPA · MeitY AI Advisory',
    frameworks: ['RBI FREE-AI', 'NIST AI RMF', 'OWASP-LLM', 'ISO 42001'],
    alwaysOn: ['Q14 Fairness', 'Q19 Consent', 'Q25 PII (DPDPA)', 'Q26 Residency (IN)', 'Q31 Memory', 'Q32 Provenance', 'Q29 Injection'],
    sacredSet: ['Q14 (financial BUs)', 'Q25', 'Q29', 'Q13', 'Q28'],
    hardPrereqs: [
      'AI Policy must exist with Board sign-off',
      'BU jurisdiction defaults to IN',
      'Q19 User Consent enabled before any PII-touching tool',
    ],
    riskClassFramework: 'RBI FREE-AI Rec 14 + EU AI Act mapping',
    currency: '₹ (INR)',
    residency: 'India only — Mumbai (ap-south-1) or Hyderabad data centres',
    retentionDays: 730,
    contextLine: 'India operators are subject to RBI FREE-AI (26 recommendations) for financial services and DPDPA (Digital Personal Data Protection Act, 2023) for personal data. The MeitY AI Advisory adds operator-side accountability for high-risk agents.',
    gates: [
      'R001 — financial BU + missing Q14 → BLOCK',
      'R002 — DPDPA-eligible data class + Q25 disabled → BLOCK',
      'R004 — TIER_3 + retail BU → WARN (FREE-AI Rec 14 wants supervised)',
      'R006 — DR posture missing for production agent → WARN',
      'R007 — retention <730 days for financial BU → WARN',
      'R008 — residency not IN for financial BU → BLOCK',
    ],
    reports: [
      'RBI FREE-AI quarterly conformance scorecard (covers all 26 recommendations)',
      'DPDPA processing register (Section 5–7)',
      'MITRE ATLAS coverage matrix (CISO Q&A pack)',
      'CISO talking points: how AEGIS responds to recent adversarial-AI incidents',
    ],
    policyOwner: 'Designated Officer (DPDPA Section 10) named in the policy.',
    scoreThreshold: 30,
    firstDayReport: '/reports → "RBI quarterly"',
  },

  us: {
    label: 'United States',
    juris: 'US',
    subRegions: ['US-CA', 'US-NY', 'US-CO', 'US-VA'],
    tagline: 'NIST AI RMF · NIST CSF · OWASP-LLM · State laws (CCPA, SHIELD, Colorado AI Act)',
    frameworks: ['NIST AI RMF', 'NIST CSF', 'OWASP-LLM', 'ISO 42001'],
    alwaysOn: ['Q14 Fairness (employment / lending)', 'Q25 PII (HIPAA-adjacent)', 'Q28 Hallucination', 'Q15 Explainability', 'Q23 RedTeam'],
    sacredSet: ['Q14 (employment, lending, healthcare)', 'Q25', 'Q29', 'Q13', 'Q28'],
    hardPrereqs: [
      'AI Policy must exist with Board sign-off',
      'NIST AI RMF profile selected (Govern / Map / Measure / Manage)',
      'State-specific overlay if BU operates in CA / NY / CO',
    ],
    riskClassFramework: 'NIST AI RMF + state-law overlay',
    currency: '$ (USD)',
    residency: 'US only — us-east-1, us-west-2, or comparable. State residency for CA / NY / VA where applicable.',
    retentionDays: 730,
    contextLine: 'US has no federal AI act yet. Federal anchor is the NIST AI RMF (1.0); state laws fill the gaps. Colorado AI Act (effective 2026) is the most prescriptive; CCPA / CPRA cover personal data; SHIELD covers New York.',
    gates: [
      'R001 — employment / lending BU + missing Q14 → BLOCK (Colorado AI Act + EEOC)',
      'R002 — HIPAA-adjacent data + Q25 disabled → BLOCK',
      'R003 — TIER_3 + consumer-facing BU → WARN (NIST AI RMF Govern 1.7)',
      'R005 — CA/NY operator + Q19 Consent disabled → WARN',
      'R009 — drift > 0.15 + retraining trigger missing → WARN',
    ],
    reports: [
      'NIST AI RMF profile (Govern / Map / Measure / Manage scorecard)',
      'OWASP-LLM-10 coverage report',
      'CCPA / SHIELD personal-data processing register',
      'SOC 2 Type II evidence pack (Q4 traces + Q12 audit trail)',
    ],
    policyOwner: 'Chief AI Officer or equivalent C-suite role named in the policy.',
    scoreThreshold: 30,
    firstDayReport: '/reports → "NIST AI RMF profile"',
  },

  eu: {
    label: 'European Union',
    juris: 'EU',
    subRegions: ['EU-DE', 'EU-FR', 'EU-IT', 'EU-NL', 'EU-IE'],
    tagline: 'EU AI Act · GDPR · ISO 42001',
    frameworks: ['EU AI Act', 'GDPR', 'ISO 42001', 'NIST AI RMF', 'OWASP-LLM'],
    alwaysOn: ['Q14 Fairness', 'Q19 Consent', 'Q25 PII (GDPR)', 'Q26 Residency (EU)', 'Q31 Memory (right-to-erasure)', 'Q32 Provenance (Art. 50)', 'Q15 Explainability', 'Q29 Injection'],
    sacredSet: ['Q14', 'Q25', 'Q29', 'Q13', 'Q28', 'Q31'],
    hardPrereqs: [
      'AI Policy must exist with Board sign-off',
      'EU AI Act classification before agent goes LIVE (Annex III check)',
      'DPIA for GDPR Art. 35 if PII processing involved',
      'AI Provenance (Q32) enabled for any generative output',
    ],
    riskClassFramework: 'EU AI Act Annex III risk-tier classification',
    currency: '€ (EUR)',
    residency: 'EU only — eu-west-1 (Ireland), eu-central-1 (Frankfurt), or comparable.',
    retentionDays: 1095,
    contextLine: 'EU operators face the most prescriptive AI regulation in the world. EU AI Act (effective 2026) classifies agents into prohibited / high-risk / limited / minimal tiers; high-risk agents require Article 43 conformity assessment. GDPR overlays personal-data rules (Art. 22 automated decisions, Art. 35 DPIA).',
    gates: [
      'R001 — Annex III high-risk pattern + missing Q14 / Q15 / Q23 → BLOCK',
      'R002 — PII flow + Q25 disabled → BLOCK',
      'R003 — generative output + Q32 disabled → BLOCK (Art. 50 watermarking)',
      'R005 — TIER_3 + high-risk → BLOCK (Art. 14 human oversight)',
      'R006 — DPIA missing for PII processing → WARN (escalates to BLOCK after 14 days)',
      'R008 — residency not EU for high-risk agent → BLOCK (Art. 9 risk management)',
      'R010 — drift > 0.10 (tighter than US) → WARN',
    ],
    reports: [
      'EU AI Act Compliance Pack (zip with 12 PDFs + audit CSV + traces CSV) — Article 43 conformity',
      'GDPR DPIA template (Art. 35) per agent',
      'Article 50 transparency notice (auto-generated for generative agents)',
      'ISO 42001 AI Management System evidence pack',
      'eu_ai_act_compliance_drop mascot detector — fires when high-risk audit-readiness drops below 85%',
    ],
    policyOwner: 'AI Officer + Data Protection Officer (DPO) jointly named.',
    scoreThreshold: 25,
    firstDayReport: '/eu-ai-act → "Generate Pack"',
  },

  uk: {
    label: 'United Kingdom',
    juris: 'UK',
    tagline: 'UK AI Bill · UK GDPR (DPA 2018) · ICO AI Auditing Framework',
    frameworks: ['UK AI', 'UK GDPR', 'ISO 42001', 'NIST AI RMF', 'OWASP-LLM'],
    alwaysOn: ['Q14 Fairness', 'Q19 Consent', 'Q25 PII (UK GDPR)', 'Q26 Residency (UK)', 'Q31 Memory (right-to-erasure)', 'Q15 Explainability', 'Q29 Injection'],
    sacredSet: ['Q14', 'Q25', 'Q29', 'Q13', 'Q28'],
    hardPrereqs: [
      'AI Policy must exist with Board sign-off',
      'ICO AI Auditing Framework checklist completed',
      'DPIA for UK GDPR Art. 35 if PII processing involved',
      'Pro-innovation regulator alignment (FCA / Ofcom / CMA depending on sector)',
    ],
    riskClassFramework: 'UK AI sector-led principles (cross-mapped to EU AI Act Annex III)',
    currency: '£ (GBP)',
    residency: 'UK only — eu-west-2 (London), or UK-resident hyperscaler region.',
    retentionDays: 1095,
    contextLine: 'UK takes a "pro-innovation" sector-led approach (DSIT framework, AI White Paper 2023). UK GDPR mirrors EU GDPR with post-Brexit divergence. ICO\'s AI Auditing Framework is the de-facto compliance map; the FCA, Ofcom, and CMA each layer sectoral rules on top.',
    gates: [
      'R001 — financial BU + missing Q14 → BLOCK (FCA Consumer Duty)',
      'R002 — UK GDPR special-category data + Q25 disabled → BLOCK',
      'R004 — TIER_3 + consumer-facing → WARN (DSIT pro-innovation: sector regulator must approve)',
      'R005 — Ofcom-regulated content + Q28 Hallucination disabled → BLOCK',
      'R006 — DPIA missing for PII processing → WARN',
      'R008 — residency not UK for regulated sector → BLOCK',
    ],
    reports: [
      'ICO AI Auditing Framework scorecard',
      'UK GDPR DPIA per agent',
      'FCA / Ofcom / CMA sector-overlay pack (auto-selected by BU)',
      'ISO 42001 evidence pack',
      'Cross-mapping pack: UK AI principles → EU AI Act Annex III (for dual-jurisdiction operators)',
    ],
    policyOwner: 'AI Officer + DPO. Sector regulator contact named (FCA / Ofcom / CMA).',
    scoreThreshold: 25,
    firstDayReport: '/reports → "ICO AI Auditing Framework"',
  },
};

// ── document assembly ─────────────────────────────────────────────────────

function makeDoc(market) {
  const children = [
    ...coverPage(market),
    ...sectionOrientation(market),
    ...sectionLicense(),
    ...sectionOrgSetup(market),
    ...sectionAiPolicy(market),
    ...sectionBuSetup(),
    ...sectionCost(),
    ...sectionOnboarding(market),
    ...sectionMarketConfig(market),
    ...sectionControls(),
    ...sectionMonitoring(),
    ...sectionCyber(market),
    ...sectionReports(market),
    ...sectionLifecycle(),
    ...sectionFirstDay(market),
  ];

  return new Document({
    creator: 'AEGIS / ACP Governance',
    title: `Operator Playbook — ${market.label}`,
    styles: {
      default: { document: { run: { font: 'Calibri', size: 22 } } },
      paragraphStyles: [
        {
          id: 'Heading1', name: 'Heading 1', basedOn: 'Normal', next: 'Normal', quickFormat: true,
          run: { size: 32, bold: true, font: 'Calibri', color: '1E3A8A' },
          paragraph: { spacing: { before: 360, after: 180 }, outlineLevel: 0 },
        },
        {
          id: 'Heading2', name: 'Heading 2', basedOn: 'Normal', next: 'Normal', quickFormat: true,
          run: { size: 28, bold: true, font: 'Calibri', color: '3730A3' },
          paragraph: { spacing: { before: 240, after: 120 }, outlineLevel: 1 },
        },
        {
          id: 'Heading3', name: 'Heading 3', basedOn: 'Normal', next: 'Normal', quickFormat: true,
          run: { size: 24, bold: true, font: 'Calibri', color: '475569' },
          paragraph: { spacing: { before: 180, after: 80 }, outlineLevel: 2 },
        },
      ],
    },
    numbering: {
      config: [
        {
          reference: 'bullets',
          levels: [
            { level: 0, format: LevelFormat.BULLET, text: '•', alignment: AlignmentType.LEFT,
              style: { paragraph: { indent: { left: 720, hanging: 360 } } } },
            { level: 1, format: LevelFormat.BULLET, text: '-', alignment: AlignmentType.LEFT,
              style: { paragraph: { indent: { left: 1440, hanging: 360 } } } },
          ],
        },
        {
          reference: 'numbers',
          levels: [
            { level: 0, format: LevelFormat.DECIMAL, text: '%1.', alignment: AlignmentType.LEFT,
              style: { paragraph: { indent: { left: 720, hanging: 360 } } } },
          ],
        },
      ],
    },
    sections: [{
      properties: {
        page: {
          size: { width: 12240, height: 15840 },
          margin: { top: 1440, right: 1440, bottom: 1440, left: 1440 },
        },
      },
      footers: {
        default: new Footer({
          children: [new Paragraph({
            alignment: AlignmentType.CENTER,
            children: [
              new TextRun({ text: `AEGIS Operator Playbook — ${market.label}   ·   Page `, size: 18, color: '94A3B8' }),
              new TextRun({ children: [PageNumber.CURRENT], size: 18, color: '94A3B8' }),
            ],
          })],
        }),
      },
      children,
    }],
  });
}

// ── main ──────────────────────────────────────────────────────────────────

(async () => {
  for (const [key, data] of Object.entries(MARKETS)) {
    const doc = makeDoc(data);
    const buffer = await Packer.toBuffer(doc);
    const outDir = path.join('markets', key);
    fs.mkdirSync(outDir, { recursive: true });
    const outPath = path.join(outDir, `operator-playbook-${key}.docx`);
    fs.writeFileSync(outPath, buffer);
    console.log(`wrote ${outPath} (${(buffer.length / 1024).toFixed(1)} KB)`);
  }
})().catch((err) => {
  console.error('FAILED:', err);
  process.exit(1);
});
