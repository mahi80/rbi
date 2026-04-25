import { Result, Tag } from 'antd';
import { useLocation } from 'react-router-dom';

const PHASE_NOTES: Record<string, { phase: string; eta: string; summary: string }> = {
  '/cyber-risk/attack-surface': {
    phase: 'Phase 2',
    eta: '~2 days',
    summary: 'Re-render the governance graph as an attack-surface view: every agent → every tool → every MCP server → every external API → every data source, coloured by exposure (PII, financial, external network).',
  },
  '/cyber-risk/threat-detections': {
    phase: 'Phase 3',
    eta: '~3 days',
    summary: 'ATLAS-mapped detections (multi-turn jailbreak, tool-call abuse, after-hours financial action, data exfil, MCP behaviour change, inter-agent collusion) running every 60s on the audit log.',
  },
  '/cyber-risk/playbooks': {
    phase: 'Phase 4',
    eta: '~2 days',
    summary: 'Pre-wired AI-IR runbooks for agent compromise, MCP server compromise, prompt-injection-driven leak, and model poisoning. Step-by-step checklists with auto-action hints (auto-flip autonomy to TIER_1, etc.).',
  },
  '/cyber-risk/threat-intel': {
    phase: 'Phase 5',
    eta: '~1.5 days',
    summary: 'Curated AI-specific feeds layered on top of the existing OSV / GitHub Advisory pipeline: Protect AI Huntr, OWASP LLM Top 10, HiddenLayer / Lakera advisories.',
  },
  '/cyber-risk/quantification': {
    phase: 'Phase 6',
    eta: '~2 days',
    summary: 'FAIR-style ₹ exposure per agent (SLE × ARO = ALE) and an aggregate roll-up for the board deck. CSV + PDF export.',
  },
};

export default function ComingSoon() {
  const { pathname } = useLocation();
  const note = PHASE_NOTES[pathname];
  return (
    <div style={{ padding: 24 }}>
      <Result
        status="info"
        icon={<span style={{ fontSize: 48 }}>🛠️</span>}
        title="Coming soon"
        subTitle={
          note ? (
            <div style={{ maxWidth: 720, margin: '0 auto' }}>
              <Tag color="blue" style={{ marginBottom: 8 }}>
                {note.phase} · {note.eta}
              </Tag>
              <p style={{ marginTop: 8 }}>{note.summary}</p>
            </div>
          ) : (
            'This Cyber Risk tab is part of a later phase of the v54 roadmap.'
          )
        }
      />
    </div>
  );
}
