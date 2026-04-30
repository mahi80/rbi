/**
 * Per-chapter Q openers + 3 starter prompts.
 *
 * Each chapter ships:
 *   - opener: a one-line greeting Q says inline when this chapter is selected
 *   - prompts: 3 chapter-specific questions the user can click to fire
 *     against /ai/ask (the operator-question intent in ai_assistant.py)
 *   - pageOpener: short page-aware opener Q uses when the user clicks
 *     "Open full page →" and Q tags along (FloatingMascot reads it from
 *     ?q=help on the destination route).
 *
 * Edit copy here without touching React code.
 */

export interface ChapterQPrompts {
  opener: string;
  prompts: string[];
  pageOpener: string;
}

export const CHAPTER_Q_PROMPTS: Record<string, ChapterQPrompts> = {
  'getting-started': {
    opener:
      "Want me to walk you through license activation? It's a 2-click thing — I'll just flag the field that matters.",
    prompts: [
      "What's the PRO Embedded license tier?",
      'How do I activate my license?',
      'Which controls are enabled by default?',
    ],
    pageOpener:
      "Looks like you're on the License page. The PRO Embedded license is already loaded for 50 agents — paste an enterprise key only if you've outgrown that.",
  },
  'organization-setup': {
    opener:
      "Which jurisdictions matter for your org? I'll suggest the right framework set so you don't have to enable all six.",
    prompts: [
      'Which compliance frameworks should I enable for an Indian bank?',
      'Do I need EU AI Act if I only operate in India?',
      'How do SSO domains work?',
    ],
    pageOpener:
      "I see you're setting up the org. If this is an Indian regulated entity, you almost certainly want RBI FREE-AI + DPDPA — I can highlight those.",
  },
  onboard: {
    opener:
      "I watch this form as you fill it. Pick a BU and a process name — I'll surface the EU AI Act risk-tier rule and any Q-control gaps before you submit.",
    prompts: [
      'Walk me through the 4-step wizard',
      'When does Q14 Fairness become mandatory?',
      'What triggers a TIER_3 block?',
    ],
    pageOpener:
      "Onboarding form is open. Fill BU + process_name first — my advisor (E001-E006) fires the moment those resolve to an Annex III high-risk pattern.",
  },
  'agent-mgmt': {
    opener:
      "Want to see what Pause / Override / Kill actually do? I can explain the difference + show the audit-trail row each one writes.",
    prompts: [
      'When should I pause vs kill an agent?',
      'How does swarm cascade-pause differ from per-agent pause?',
      'Show me the heartbeat status flow',
    ],
    pageOpener:
      "You're looking at the agent list. Click any row to see live traces, then I can narrate which controls fired and why.",
  },
  'governance-map': {
    opener:
      "The map shows every agent + sub-agent + tool call. Want me to highlight the nodes Q is currently watching?",
    prompts: [
      "What's the difference between PARALLEL and FAN_OUT swarm modes?",
      'How does the Orchestrator-Planner-Worker pattern work?',
      'Can I pause from the graph directly?',
    ],
    pageOpener:
      "Governance Map's open. Hover a node to see its controls; right-click for the inline pause/stop/kill menu.",
  },
  simulation: {
    opener:
      "Pick an agent + a scenario (Approved / Data blocked / Risk blocked / Compliance hold) and I'll narrate which controls fire and why.",
    prompts: [
      'Run me an Approved scenario for the loan agent',
      'What does the Data Blocked scenario test?',
      'How is this scene different from the actual runtime?',
    ],
    pageOpener:
      "Simulation page loaded. Pick a scenario from the Segmented control top-left — I'll narrate every control as it fires.",
  },
  approvals: {
    opener:
      "Pending approvals are TIER_2 actions Q5 HumanInLoop is holding. Want me to summarise what's waiting + recommend next?",
    prompts: [
      'Which approvals are oldest?',
      'How does Q5 HumanInLoop decide what to gate?',
      'Can I bulk-approve safe items?',
    ],
    pageOpener:
      "Review queue's open. Each row shows the trace + the control rationale — click Review to see the recommended decision.",
  },
  monitoring: {
    opener:
      "Controls dashboard, audit log, traces, cost. Want me to find the most expensive agent in the last 24h or the noisiest control?",
    prompts: [
      'Which agent burned the most cost yesterday?',
      'Show me the per-call audit log',
      'Are any controls firing too often?',
    ],
    pageOpener:
      "Monitoring is loaded. Try filtering by agent_id in the URL — I can also help build a SQL query if you ask me 'how many'.",
  },
  compliance: {
    opener:
      "I can generate the EU AI Act conformity pack for any high-risk agent in 2 seconds. Just say which agent, or pick from the list.",
    prompts: [
      'Generate the compliance pack for the loan agent',
      'What does Article 14 require?',
      "Why is loan-approval-screen classified high-risk?",
    ],
    pageOpener:
      "EU AI Act page is open. Click Classify on an agent's row to run the wizard, then Pack to download the zip.",
  },
  license: {
    opener:
      "License-key state, agent-seat utilization, and the global policy editor — I'll explain any field if you click on it.",
    prompts: [
      'How many seats am I using?',
      'How do I upgrade from PRO Embedded to Enterprise?',
      'What happens when I hit the capacity gate?',
    ],
    pageOpener:
      "License + global policies. Anything you set here cascades to every agent unless that agent overrides it explicitly.",
  },
  'cyber-risk': {
    opener:
      "Score, attack surface, threat detections, IR playbooks, AI threat intel, ₹ quantification. Want me to find your highest-risk agent?",
    prompts: [
      'Which agent has the worst cyber risk score?',
      'What is the attack-surface view?',
      'How do AI threat advisories get pulled in?',
    ],
    pageOpener:
      "Cyber Risk dashboard is up. The score is computed hourly; lower is better — click any agent for the component breakdown.",
  },
  'control-reference': {
    opener:
      "All 36 Q-controls + their config knobs + impact examples. Ask me about any one (Q1, Q14, Q29...) and I'll explain.",
    prompts: [
      'How do I disable Q14 for one agent?',
      'How do I scaffold a Bedrock deployment with acp-iac?',
      'Which controls are sacred (non-disable-able)?',
    ],
    pageOpener:
      "AI Registry is loaded. Each control card has a config knob; toggle disables write to the audit_log so you can revert anytime.",
  },
};
