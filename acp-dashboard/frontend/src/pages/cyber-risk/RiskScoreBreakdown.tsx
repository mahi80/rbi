import { Card, Tag, Tooltip, Typography, Space, Empty } from 'antd';
import { Link } from 'react-router-dom';
import type { CyberRiskBreakdown, CyberRiskComponent } from '../../api/hooks/useCyberRisk';

const { Text } = Typography;

const COMPONENT_LABELS: Record<string, string> = {
  autonomy_blast: 'Autonomy × Blast',
  injection_24h: 'Injection (24h)',
  pii_exposure: 'PII Exposure',
  mcp_trust: 'MCP Trust',
  drift: 'Drift',
  cost_anomaly: 'Cost Anomaly',
  hallucination: 'Hallucination',
  untrusted_deps: 'Untrusted Deps',
};

const COMPONENT_COLORS: Record<string, string> = {
  autonomy_blast: '#6366f1',
  injection_24h: '#dc2626',
  pii_exposure: '#ea580c',
  mcp_trust: '#a855f7',
  drift: '#14b8a6',
  cost_anomaly: '#eab308',
  hallucination: '#f59e0b',
  untrusted_deps: '#0ea5e9',
};

function tierColor(tier: string): string {
  if (tier === 'CRITICAL') return '#dc2626';
  if (tier === 'HIGH') return '#ea580c';
  if (tier === 'MEDIUM') return '#eab308';
  return '#16a34a';
}

function rawSummary(c: CyberRiskComponent): string {
  if (c.id === 'autonomy_blast' && c.raw && typeof c.raw === 'object') {
    const r = c.raw as { tier_num: number; max_blast: number };
    return `tier ${r.tier_num} × blast ${r.max_blast}`;
  }
  if (c.id === 'mcp_trust' && c.raw && typeof c.raw === 'object') {
    const r = c.raw as { bad: number; total: number; pct: number };
    return `${r.bad}/${r.total} bad (${r.pct}%)`;
  }
  if (c.id === 'drift' && c.raw && typeof c.raw === 'object') {
    const r = c.raw as { override_rate: number; accuracy: number };
    const ov = ((r.override_rate ?? 0) * 100).toFixed(0);
    const ac = ((r.accuracy ?? 0) * 100).toFixed(0);
    return `override ${ov}% / accuracy ${ac}%`;
  }
  if (c.id === 'cost_anomaly') {
    return `${c.raw}% utilisation`;
  }
  return String(c.raw);
}

interface Props {
  breakdown: CyberRiskBreakdown | undefined;
  loading?: boolean;
  /** Compact mode hides the trend sparkline + the explainer text. */
  compact?: boolean;
}

export default function RiskScoreBreakdown({ breakdown, loading, compact }: Props) {
  if (loading) {
    return <Card loading style={{ minHeight: 220 }} />;
  }
  if (!breakdown) {
    return <Empty description="No risk score yet" />;
  }

  const { score, tier, baseline, components, trend } = breakdown;
  const totalContribution = components.reduce((acc, c) => acc + c.contribution, 0) || 1;

  return (
    <div>
      <Space size="large" align="center" style={{ marginBottom: 16 }}>
        <div
          style={{
            width: 96,
            height: 96,
            borderRadius: 48,
            border: `4px solid ${tierColor(tier)}`,
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
          }}
        >
          <Text strong style={{ fontSize: 32, color: tierColor(tier), lineHeight: 1 }}>
            {score}
          </Text>
          <Text type="secondary" style={{ fontSize: 11 }}>/ 100</Text>
        </div>
        <Space direction="vertical" size={2}>
          <Tag color={tierColor(tier)} style={{ fontSize: 13, padding: '2px 10px' }}>
            {tier}
          </Tag>
          {baseline && (
            <Tag color="default">BASELINE (cold start)</Tag>
          )}
          {!compact && (
            <Text type="secondary" style={{ fontSize: 12 }}>
              {breakdown.audit_count_24h} audit rows in last 24h · raw {breakdown.raw_computed}
            </Text>
          )}
        </Space>
      </Space>

      <div style={{ marginBottom: 12 }}>
        <Text type="secondary" style={{ fontSize: 12 }}>Contribution by signal</Text>
      </div>
      <div
        style={{
          display: 'flex',
          height: 28,
          borderRadius: 6,
          overflow: 'hidden',
          background: '#f1f5f9',
          marginBottom: 8,
        }}
      >
        {components.map((c) => {
          const widthPct = (c.contribution / totalContribution) * 100;
          if (widthPct < 0.5) return null;
          return (
            <Tooltip
              key={c.id}
              title={
                <div>
                  <div><strong>{COMPONENT_LABELS[c.id] || c.id}</strong></div>
                  <div>weight {(c.weight * 100).toFixed(0)}% · subscore {c.subscore}/100</div>
                  <div>contribution {c.contribution} pts</div>
                  <div style={{ marginTop: 4, opacity: 0.85 }}>{rawSummary(c)}</div>
                </div>
              }
            >
              <Link
                to={c.evidence_url}
                style={{
                  width: `${widthPct}%`,
                  background: COMPONENT_COLORS[c.id] || '#94a3b8',
                  display: 'block',
                  cursor: 'pointer',
                }}
              />
            </Tooltip>
          );
        })}
      </div>

      <Space size={8} wrap>
        {components.map((c) => (
          <Tag
            key={c.id}
            color={c.contribution > 0 ? undefined : 'default'}
            style={{ borderLeft: `3px solid ${COMPONENT_COLORS[c.id] || '#94a3b8'}` }}
          >
            {COMPONENT_LABELS[c.id] || c.id}: {c.contribution}
          </Tag>
        ))}
      </Space>

      {!compact && trend && trend.length > 1 && (
        <div style={{ marginTop: 16 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>Trend (last {trend.length} points)</Text>
          <div
            style={{
              display: 'flex',
              alignItems: 'flex-end',
              height: 48,
              gap: 2,
              marginTop: 4,
              borderBottom: '1px solid #e2e8f0',
            }}
          >
            {trend.map((p, i) => (
              <Tooltip key={i} title={`${new Date(p.t).toLocaleString()} → ${p.s}`}>
                <div
                  style={{
                    flex: 1,
                    height: `${Math.max(2, (p.s / 100) * 48)}px`,
                    background: tierColor(
                      p.s >= 81 ? 'CRITICAL' : p.s >= 61 ? 'HIGH' : p.s >= 31 ? 'MEDIUM' : 'LOW',
                    ),
                    borderRadius: 2,
                  }}
                />
              </Tooltip>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
