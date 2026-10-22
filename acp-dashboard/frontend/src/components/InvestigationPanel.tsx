/**
 * InvestigationPanel — what the AEGIS async tier adds to a HITL card in place
 * (roadmap 2.4b / #6): blast radius graph, minimum-cut mitigation plan, attacker
 * simulation twin, containment timeline, campaign context.
 *
 * Reads `args.investigation` written by POST /api/approvals/{id}/context. Every
 * value here is abstract (node ids, counts, rates) — there is no payload to show.
 */
import type { ReactNode } from 'react';
import { Tag, Tooltip, Typography } from 'antd';

const { Text } = Typography;

type Node = { id: string; type: string; d: number; s: number };
type Edge = { a: string; r: string; b: string };
type Step = {
  n: number; action: string; target: string; why: string; protects: string[];
  reduction: number | null; disruption: number | null; rollback: string; hitl: boolean;
};
export type Investigation = {
  verdict?: string;
  tier?: string;
  blast_radius?: {
    nodes?: Node[]; edges?: Edge[]; counts?: Record<string, number>; nodes_reached?: number;
    critical?: { id: string; type: string; distance: number }[];
    choke_edges?: { edge: string; protects: string[] }[];
    walkers?: string[]; truncated?: string[]; earliest_touch?: string | null;
  };
  plan?: {
    steps?: Step[]; protected?: string[]; unprotected?: string[];
    disruption?: number | null; efficiency?: number | null; note?: string;
  };
  twin?: {
    skipped?: string; personas?: number; rounds?: number; exposure?: number | null; with_plan?: number | null;
    plan_effectiveness?: number | null; median_rounds?: number | null; low_sample?: boolean;
    by_archetype?: Record<string, { n: number; crown: number }>; top_cuts?: { edge: string; futures_killed: number }[];
    persona_source?: string;
  };
  containment?: { step: number; action: string; target: string; before: number; after: number; shrank: boolean; new_nodes: string[] }[];
  campaign?: {
    events?: number; window_min?: number; sources?: string[]; endpoints?: number; requests_per_min?: number;
    waf_blocked?: number; attack_classes?: string[]; cross_owner_reads?: number; cross_owner_writes?: number;
    span_minutes?: number; first_event_at?: string;
  };
};

const CRITICAL = 0.85;
const TYPE_COLOR: Record<string, string> = {
  account: '#2563eb', account_privileged: '#1d4ed8', session: '#7c3aed', token: '#7c3aed',
  host: '#0891b2', server: '#0e7490', jump_host: '#b45309', domain_controller: '#b91c1c',
  core_banking_db: '#b91c1c', swift_gateway: '#b91c1c', storage_bucket_pii: '#b91c1c', mule_account: '#b91c1c',
  ip: '#6b7280', domain: '#6b7280', cloud_role: '#d97706', file_server: '#b45309', bank_account: '#059669',
};
const nodeColor = (n: Node) => (n.s >= CRITICAL ? '#dc2626' : TYPE_COLOR[n.type] || '#4b5563');
const pct = (v: number | null | undefined) => (v == null ? '—' : `${Math.round(v * 100)} %`);

/** Columns by hop distance; rows spread evenly. Small, deterministic, no layout library. */
function BlastGraph({ nodes, edges, contained }: { nodes: Node[]; edges: Edge[]; contained: Set<string> }) {
  const byD = new Map<number, Node[]>();
  nodes.forEach(n => byD.set(n.d, [...(byD.get(n.d) || []), n]));
  const depths = [...byD.keys()].sort((a, b) => a - b);
  const W = 520, colW = Math.max(120, W / Math.max(1, depths.length));
  const rowsMax = Math.max(...depths.map(d => byD.get(d)!.length), 1);
  const H = Math.min(360, 46 * rowsMax + 30);
  const pos = new Map<string, { x: number; y: number }>();
  depths.forEach((d, ci) => {
    const col = byD.get(d)!;
    col.forEach((n, ri) => pos.set(n.id, { x: ci * colW + 60, y: ((ri + 1) * H) / (col.length + 1) }));
  });
  return (
    <svg width="100%" viewBox={`0 0 ${Math.max(W, depths.length * colW)} ${H}`} style={{ background: '#f8fafc', borderRadius: 6 }}>
      <defs>
        <marker id="inv-arrow" markerWidth="6" markerHeight="6" refX="6" refY="3" orient="auto">
          <path d="M0,0 L6,3 L0,6 z" fill="#9ca3af" />
        </marker>
      </defs>
      {edges.map((e, i) => {
        const a = pos.get(e.a), b = pos.get(e.b);
        if (!a || !b) return null;
        return (
          <g key={i}>
            <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke="#9ca3af" strokeWidth={1} markerEnd="url(#inv-arrow)" />
            <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 4} fontSize={7} fill="#6b7280" textAnchor="middle">{e.r}</text>
          </g>
        );
      })}
      {nodes.map(n => {
        const p = pos.get(n.id)!;
        const cut = contained.has(n.id);
        return (
          <g key={n.id}>
            <circle cx={p.x} cy={p.y} r={n.s >= CRITICAL ? 7 : 5} fill={cut ? '#ffffff' : nodeColor(n)}
              stroke={cut ? '#16a34a' : nodeColor(n)} strokeWidth={cut ? 2 : 1} strokeDasharray={cut ? '2 2' : undefined} />
            <text x={p.x} y={p.y - 10} fontSize={8} fill="#111827" textAnchor="middle">{n.id.slice(0, 18)}</text>
            <text x={p.x} y={p.y + 16} fontSize={7} fill="#6b7280" textAnchor="middle">{n.type}</text>
          </g>
        );
      })}
      {depths.map((d, ci) => (
        <text key={d} x={ci * colW + 60} y={H - 4} fontSize={8} fill="#9ca3af" textAnchor="middle">{d === 0 ? 'seed' : `hop ${d}`}</text>
      ))}
    </svg>
  );
}

function Bar({ label, value, color }: { label: string; value: number | null | undefined; color: string }) {
  const v = Math.max(0, Math.min(1, value ?? 0));
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 10 }}>
      <span style={{ width: 92, color: '#374151' }}>{label}</span>
      <div style={{ flex: 1, height: 8, background: '#e5e7eb', borderRadius: 4, overflow: 'hidden' }}>
        <div style={{ width: `${v * 100}%`, height: '100%', background: color }} />
      </div>
      <span style={{ width: 40, textAlign: 'right', fontFamily: 'monospace' }}>{pct(value)}</span>
    </div>
  );
}

const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <div style={{ marginTop: 6 }}>
    <Text strong style={{ fontSize: 10, color: '#374151' }}>{title}</Text>
    <div style={{ marginTop: 2 }}>{children}</div>
  </div>
);

export function InvestigationPanel({ inv }: { inv: Investigation }) {
  const br = inv.blast_radius, plan = inv.plan, twin = inv.twin, cont = inv.containment || [], camp = inv.campaign;
  const contained = new Set<string>(cont.map(c => c.target));
  const counts = br?.counts || {};
  return (
    <div style={{ background: '#fff', border: '1px solid #e5e7eb', borderRadius: 6, padding: '8px 10px', marginTop: 4 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <Text strong style={{ fontSize: 11 }}>Investigation (async tier{inv.tier && inv.tier !== 'async' ? ` · ${inv.tier}` : ''})</Text>
        <Text type="secondary" style={{ fontSize: 10 }}>verdict unchanged: <Tag style={{ fontSize: 10 }}>{inv.verdict || '?'}</Tag></Text>
      </div>

      {camp && (
        <Section title="Campaign context (before triage)">
          <Text style={{ fontSize: 10 }}>
            {camp.events ?? '?'} events / {camp.window_min ?? '?'} min across {(camp.sources || []).join(', ') || 'one source'} ·
            {' '}{camp.endpoints ?? '?'} endpoints at {camp.requests_per_min ?? '?'}/min ·
            {' '}WAF blocked {camp.waf_blocked ?? 0}{camp.attack_classes?.length ? ` (${camp.attack_classes.join(', ')})` : ''} ·
            {' '}cross-owner reads {camp.cross_owner_reads ?? 0} / writes {camp.cross_owner_writes ?? 0} · span {camp.span_minutes ?? '?'} min
          </Text>
        </Section>
      )}

      {br && (
        <Section title={`Blast radius — ${br.nodes_reached ?? br.nodes?.length ?? 0} nodes reached, ${(br.critical || []).length} critical`}>
          <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginBottom: 4 }}>
            {Object.entries(counts).map(([k, v]) => <Tag key={k} style={{ fontSize: 10 }}>{k}: {v}</Tag>)}
            {(br.critical || []).map(c => (
              <Tooltip key={c.id} title={`${c.type} · ${c.distance} hop(s) from the seed`}>
                <Tag color={contained.has(c.id) ? 'green' : 'red'} style={{ fontSize: 10 }}>{contained.has(c.id) ? '✓ ' : ''}{c.id}</Tag>
              </Tooltip>
            ))}
            {(br.truncated || []).length > 0 && <Tag color="orange" style={{ fontSize: 10 }}>time-boxed: {br.truncated!.join(', ')}</Tag>}
          </div>
          {br.nodes && br.nodes.length > 0 && br.edges && <BlastGraph nodes={br.nodes} edges={br.edges} contained={contained} />}
          {(br.choke_edges || []).length > 0 && (
            <div style={{ fontSize: 10, color: '#4b5563', marginTop: 3 }}>
              Choke edges: {br.choke_edges!.map(c => (
                <Tooltip key={c.edge} title={`protects ${c.protects.join(', ') || '—'}`}><code style={{ marginRight: 6 }}>{c.edge}</code></Tooltip>
              ))}
            </div>
          )}
          <Text type="secondary" style={{ fontSize: 9 }}>walkers: {(br.walkers || []).join(', ') || '—'}{br.earliest_touch ? ` · earliest touch ${br.earliest_touch}` : ''}</Text>
        </Section>
      )}

      {plan && (
        <Section title={`Mitigation plan — ${(plan.steps || []).length} step(s), protects ${(plan.protected || []).length}, disruption ${plan.disruption ?? '—'}`}>
          <table style={{ width: '100%', fontSize: 10, borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ color: '#6b7280', textAlign: 'left' }}>
                <th style={{ width: 18 }}>#</th><th>action → target</th><th>why</th><th style={{ width: 60 }}>protects</th><th style={{ width: 48 }}>radius −</th><th style={{ width: 54 }}>approval</th>
              </tr>
            </thead>
            <tbody>
              {(plan.steps || []).map(st => (
                <tr key={st.n} style={{ borderTop: '1px solid #f3f4f6', background: contained.has(st.target) ? '#f0fdf4' : undefined }}>
                  <td>{st.n}</td>
                  <td><code>{st.action}</code> → <code>{st.target}</code>{contained.has(st.target) && <Tag color="green" style={{ fontSize: 9, marginLeft: 4 }}>done</Tag>}</td>
                  <td><Tooltip title={st.rollback ? `rollback: ${st.rollback}` : undefined}>{st.why}</Tooltip></td>
                  <td>{(st.protects || []).length}</td>
                  <td>{st.reduction ?? '—'}</td>
                  <td>{st.hitl ? <Tag color="orange" style={{ fontSize: 9 }}>HITL</Tag> : <Tag color="blue" style={{ fontSize: 9 }}>auto-safe</Tag>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {(plan.unprotected || []).length > 0 && <Text type="danger" style={{ fontSize: 10 }}>No cut for: {plan.unprotected!.join(', ')} — containment by isolation only</Text>}
          {plan.note && <div><Text type="secondary" style={{ fontSize: 9 }}>{plan.note}</Text></div>}
        </Section>
      )}

      {twin && (
        <Section title={`Attacker simulation twin${twin.skipped ? ' — skipped' : ` — ${twin.personas} personas × ${twin.rounds} rounds`}`}>
          {twin.skipped ? <Text type="secondary" style={{ fontSize: 10 }}>{twin.skipped}</Text> : (
            <>
              <Bar label="exposure" value={twin.exposure} color="#dc2626" />
              <Bar label="with plan" value={twin.with_plan} color="#f59e0b" />
              <Bar label="plan stops" value={twin.plan_effectiveness} color="#16a34a" />
              <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 3 }}>
                {Object.entries(twin.by_archetype || {}).map(([k, v]) => (
                  <Tag key={k} style={{ fontSize: 9 }}>{k.replace(/_/g, ' ')}: {v.crown}/{v.n}</Tag>
                ))}
                {twin.median_rounds != null && <Tag style={{ fontSize: 9 }}>median {twin.median_rounds} rounds to a crown jewel</Tag>}
                {twin.low_sample && <Tag color="orange" style={{ fontSize: 9 }}>low sample</Tag>}
                {twin.persona_source && <Tag style={{ fontSize: 9 }}>personas: {twin.persona_source}</Tag>}
              </div>
            </>
          )}
        </Section>
      )}

      {cont.length > 0 && (
        <Section title="Containment timeline">
          {cont.map(c => (
            <div key={c.step} style={{ fontSize: 10, display: 'flex', gap: 6, alignItems: 'center' }}>
              <Tag color={c.shrank ? 'green' : 'orange'} style={{ fontSize: 9 }}>{c.shrank ? 'shrank' : 'no change'}</Tag>
              <span>#{c.step} <code>{c.action}</code> → <code>{c.target}</code>: critical {c.before} → {c.after}</span>
              {c.new_nodes.length > 0 && <Tag color="red" style={{ fontSize: 9 }}>attacker moved: {c.new_nodes.join(', ')}</Tag>}
            </div>
          ))}
        </Section>
      )}
    </div>
  );
}

export default InvestigationPanel;
