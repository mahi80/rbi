import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  List, Card, Typography, Space, Button, Tag, Popconfirm, Input, message, Alert,
  Select, Collapse, Descriptions,
} from 'antd';
import {
  CheckOutlined, CloseOutlined, WarningOutlined, DollarOutlined,
  SafetyCertificateOutlined, ClockCircleOutlined, UserOutlined,
} from '@ant-design/icons';
import { useApprovals, useApproveAction, useRejectAction } from '../api/hooks/useApprovals';
import { useAgents } from '../api/hooks/useAgents';
import { StatusBadge, TierBadge, RiskBadge } from '../components/StatusBadge';
import { InvestigationPanel, type Investigation } from '../components/InvestigationPanel';
import type { Approval, Agent } from '../api/types';
import dayjs from 'dayjs';
import relativeTime from 'dayjs/plugin/relativeTime';

dayjs.extend(relativeTime);

const { Title, Text } = Typography;

const TIER_BORDER: Record<string, string> = {
  TIER_1: '#16a34a',
  TIER_2: '#ea580c',
  TIER_3: '#dc2626',
};

/* Why this needs approval — multiple computed reasons */
function approvalReasons(item: Approval, agent?: Agent): { icon: string; text: string; severity: string }[] {
  const reasons: { icon: string; text: string; severity: string }[] = [];
  const action = (item.action || '').toLowerCase();

  // Tier-based
  if (item.tier === 'TIER_3') reasons.push({ icon: '🔴', text: 'TIER_3 autonomous agent — ALL actions require CIO approval before execution', severity: 'critical' });
  else if (item.tier === 'TIER_2') reasons.push({ icon: '🟠', text: 'TIER_2 supervised agent — requires human sign-off per governance policy (Q6 Autonomy Gate)', severity: 'high' });

  // Action-based
  if (action.includes('transaction') || action.includes('payment') || action.includes('transfer'))
    reasons.push({ icon: '💰', text: `Financial action "${item.action}" — monetary operations require explicit authorization`, severity: 'critical' });
  if (action.includes('execute'))
    reasons.push({ icon: '⚡', text: `Execution action "${item.action}" — agent wants to perform an irreversible operation`, severity: 'high' });
  if (action.includes('delete') || action.includes('drop') || action.includes('remove'))
    reasons.push({ icon: '🗑️', text: `Destructive action "${item.action}" — data deletion requires manual approval`, severity: 'critical' });
  if (action.includes('create') || action.includes('insert') || action.includes('write'))
    reasons.push({ icon: '✏️', text: `Write action "${item.action}" — agent wants to create/modify data`, severity: 'medium' });

  // Args-based (parse and check for high-value indicators)
  try {
    const args = typeof item.args === 'string' ? JSON.parse(item.args) : (item.args || {});
    const argsStr = JSON.stringify(args).toLowerCase();
    if (argsStr.includes('amount') || argsStr.includes('price') || argsStr.includes('cost'))
      reasons.push({ icon: '💵', text: 'Action involves monetary amounts — budget control (Q11) escalated for review', severity: 'high' });
    if (argsStr.includes('customer') || argsStr.includes('client') || argsStr.includes('user'))
      reasons.push({ icon: '👤', text: 'Action involves customer/client data — consent management (Q19) requires approval', severity: 'medium' });
    if (argsStr.includes('pii') || argsStr.includes('aadhaar') || argsStr.includes('pan') || argsStr.includes('ssn'))
      reasons.push({ icon: '🔒', text: 'Action involves PII data — PII/DLP scanner (Q25) flagged for review', severity: 'critical' });
  } catch { /* ignore parse errors */ }

  // Agent risk-based
  if (agent) {
    if (agent.risk === 'CRITICAL' || agent.risk === 'HIGH')
      reasons.push({ icon: '⚠️', text: `Agent is ${agent.risk} risk (cost ${((agent.cost_usd / (agent.cost_budget || 1)) * 100).toFixed(0)}% utilized, ${((agent.override_rate || 0) * 100).toFixed(0)}% override rate)`, severity: 'high' });
    if ((agent.iterations || 0) > (agent.max_iterations || 15) * 0.8)
      reasons.push({ icon: '🔄', text: `Agent near iteration limit (${agent.iterations}/${agent.max_iterations}) — loop guard (Q1) elevated risk`, severity: 'medium' });
  }

  // BU-based
  if (item.bu?.toLowerCase().includes('wealth') || item.bu?.toLowerCase().includes('lending') || item.bu?.toLowerCase().includes('banking'))
    reasons.push({ icon: '🏦', text: `Regulated BU "${item.bu}" — financial services BU requires additional oversight per RBI FREE-AI`, severity: 'medium' });

  if (reasons.length === 0)
    reasons.push({ icon: 'ℹ️', text: 'Action escalated by autonomy gate (Q6) for human approval', severity: 'low' });

  return reasons;
}

/* Risk level badge based on action type */
function actionRisk(action: string): { color: string; label: string } {
  if (action?.includes('delete') || action?.includes('drop') || action?.includes('kill')) return { color: 'red', label: 'CRITICAL' };
  if (action?.includes('transaction') || action?.includes('execute') || action?.includes('create')) return { color: 'orange', label: 'HIGH' };
  if (action?.includes('update') || action?.includes('modify')) return { color: 'gold', label: 'MEDIUM' };
  return { color: 'blue', label: 'LOW' };
}

export default function Approvals() {
  const { data: approvals, isLoading } = useApprovals();
  const { data: agentData } = useAgents();
  const approve = useApproveAction();
  const reject = useRejectAction();
  const [rejectReason, setRejectReason] = useState('');
  const [approveRationale, setApproveRationale] = useState('');
  // v35: default to 'pending' (actionable queue). 'All' dropped so this page
  // mirrors Onboarding Approvals — pick the status you want to review.
  const [filter, setFilter] = useState<string>('pending');
  const [searchParams, setSearchParams] = useSearchParams();
  const agentIdFilter = searchParams.get('agent_id') || '';

  // Agent lookup for enrichment
  const agents = agentData?.agents || [];
  const agentMap = new Map<string, Agent>();
  agents.forEach(a => { agentMap.set(a.id, a); agentMap.set(a.name, a); });
  const filterAgent = agentIdFilter ? agentMap.get(agentIdFilter) : undefined;

  const handleApprove = (id: string) => {
    approve.mutate(
      { approvalId: id, rationale: approveRationale },
      { onSuccess: () => { message.success('Approval granted'); setApproveRationale(''); } },
    );
  };

  const handleReject = (id: string) => {
    reject.mutate(
      { approvalId: id, reason: rejectReason || 'Rejected by operator' },
      { onSuccess: () => { message.success('Approval rejected'); setRejectReason(''); } },
    );
  };

  const filtered = (approvals || []).filter(a => {
    if (agentIdFilter && a.agent_id !== agentIdFilter && a.agent_name !== agentIdFilter) return false;
    return a.status === filter;
  });

  const pending = filtered.filter(a => a.status === 'pending');
  const resolved = filtered.filter(a => a.status !== 'pending');

  const renderCard = (item: Approval, showActions: boolean) => {
    const agent = agentMap.get(item.agent_id) || agentMap.get(item.agent_name);
    const risk = actionRisk(item.action);
    const reasons = approvalReasons(item, agent);

    return (
      <Card
        style={{
          borderLeft: `4px solid ${TIER_BORDER[item.tier] || '#e2e5ed'}`,
          ...(item.status === 'rejected' ? { opacity: 0.85 } : {}),
        }}
        title={
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Space size={6}>
              <Text strong style={{ fontSize: 14 }}>{item.agent_name}</Text>
              {agent?.agent_code && <Tag color="purple" style={{ fontFamily: 'monospace', fontSize: 10 }}>{agent.agent_code}</Tag>}
            </Space>
            <StatusBadge status={item.status} />
          </div>
        }
        size="small"
      >
        <Space direction="vertical" style={{ width: '100%' }} size={4}>
          {/* Why it needs approval — multiple computed reasons */}
          <div style={{
            background: '#fef3c7', border: '1px solid #fde68a', borderRadius: 6,
            padding: '8px 10px',
          }}>
            <Text strong style={{ fontSize: 11, color: '#92400e', display: 'block', marginBottom: 4 }}>
              <WarningOutlined style={{ marginRight: 4 }} />
              Why This Needs Approval ({reasons.length} reason{reasons.length > 1 ? 's' : ''}):
            </Text>
            {reasons.map((r, i) => (
              <div key={i} style={{ fontSize: 11, color: '#78350f', lineHeight: 1.6, paddingLeft: 4 }}>
                <span style={{ marginRight: 4 }}>{r.icon}</span>
                {r.text}
              </div>
            ))}
          </div>

          {/* Agent context — BU, Process, Framework, Cost */}
          <Descriptions size="small" column={2}
            labelStyle={{ fontSize: 10, color: '#6b7280', padding: '2px 6px' }}
            contentStyle={{ fontSize: 11, padding: '2px 6px' }}>
            <Descriptions.Item label="BU"><Tag>{item.bu}</Tag></Descriptions.Item>
            <Descriptions.Item label="Tier"><TierBadge tier={item.tier} /></Descriptions.Item>
            <Descriptions.Item label="Action">
              <Tag color={risk.color} style={{ fontFamily: 'monospace', fontSize: 10 }}>{item.action}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="Action Risk">
              <Tag color={risk.color} style={{ fontSize: 10 }}>{risk.label}</Tag>
            </Descriptions.Item>
            {agent && (
              <>
                <Descriptions.Item label="Framework"><Tag color="blue" style={{ fontSize: 10 }}>{agent.framework}</Tag></Descriptions.Item>
                <Descriptions.Item label="Agent Risk"><RiskBadge risk={agent.risk || 'LOW'} /></Descriptions.Item>
                <Descriptions.Item label="Cost">
                  <Text style={{ fontSize: 11 }}>
                    <DollarOutlined style={{ color: '#16a34a', marginRight: 2 }} />
                    ${(agent.cost_usd || 0).toFixed(2)} / ${agent.cost_budget || 1}
                  </Text>
                </Descriptions.Item>
                <Descriptions.Item label="Iterations">
                  {agent.iterations || 0} / {agent.max_iterations || 15}
                </Descriptions.Item>
              </>
            )}
            {item.sub_agent_name && (
              <Descriptions.Item label="Sub-Agent" span={2}>
                <Tag color="geekblue" style={{ fontSize: 10 }}>{item.sub_agent_name}</Tag>
              </Descriptions.Item>
            )}
          </Descriptions>

          {/* Action arguments — what exactly the agent wants to do */}
          {item.args && (() => {
            // args can be string or object — normalize to object
            let parsed: Record<string, unknown> = {};
            try {
              parsed = typeof item.args === 'string' ? JSON.parse(item.args) : item.args;
            } catch { parsed = {}; }
            const investigation = parsed.investigation as Investigation | undefined;
            const entries = Object.entries(parsed).filter(([k]) => k !== 'investigation');
            if (entries.length === 0 && !investigation) return null;
            return (
              <>
              {investigation && typeof investigation === 'object' && <InvestigationPanel inv={investigation} />}
              <div style={{ background: '#f8fafc', borderRadius: 6, padding: '6px 10px', marginTop: 2 }}>
                <Text strong style={{ fontSize: 10, color: '#374151' }}>Action Parameters:</Text>
                <div style={{ fontSize: 10, fontFamily: 'monospace', color: '#4b5563', marginTop: 2 }}>
                  {entries.map(([k, v]) => (
                    <div key={k}><Text type="secondary">{k}:</Text> {typeof v === 'object' ? JSON.stringify(v) : String(v).slice(0, 100)}</div>
                  ))}
                </div>
              </div>
              </>
            );
          })()}

          {/* Timing */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 4 }}>
            <Text type="secondary" style={{ fontSize: 10 }}>
              <ClockCircleOutlined style={{ marginRight: 3 }} />
              Requested {dayjs(item.created_at).fromNow()}
            </Text>
            <Text type="secondary" style={{ fontSize: 10, fontFamily: 'monospace' }}>
              {item.id.slice(0, 12)}
            </Text>
          </div>

          {/* Resolution info for resolved items */}
          {item.status !== 'pending' && (
            <div style={{
              background: item.status === 'approved' ? '#f0fdf4' : '#fef2f2',
              border: `1px solid ${item.status === 'approved' ? '#bbf7d0' : '#fecaca'}`,
              borderRadius: 6, padding: '6px 10px', marginTop: 4,
            }}>
              <Text style={{ fontSize: 11 }}>
                <UserOutlined style={{ marginRight: 4 }} />
                <strong>{item.status === 'approved' ? 'Approved' : 'Rejected'}</strong>
                {item.decided_by && <> by <Text strong>{item.decided_by}</Text></>}
                {item.decided_at && <> — {dayjs(item.decided_at).fromNow()}</>}
              </Text>
              {item.reject_reason && (
                <div style={{ fontSize: 10, color: '#dc2626', marginTop: 2 }}>
                  Reason: {item.reject_reason}
                </div>
              )}
            </div>
          )}

          {/* Approve / Reject buttons for pending */}
          {showActions && item.status === 'pending' && (
            <Space style={{ marginTop: 8 }}>
              <Popconfirm title="Approve this action?"
                description={<Input placeholder="Rationale (recorded in the audit chain)" value={approveRationale}
                  onChange={e => setApproveRationale(e.target.value)} style={{ width: 280 }} />}
                okText="Approve"
                onConfirm={() => handleApprove(item.id)}
                onCancel={() => setApproveRationale('')}>
                <Button type="primary" icon={<CheckOutlined />} size="small" loading={approve.isPending}>
                  Approve
                </Button>
              </Popconfirm>
              <Popconfirm title="Reject this action?"
                description={<Input placeholder="Reason (optional)" value={rejectReason}
                  onChange={e => setRejectReason(e.target.value)} style={{ width: 250 }} />}
                onConfirm={() => handleReject(item.id)}
                onCancel={() => setRejectReason('')}>
                <Button danger icon={<CloseOutlined />} size="small" loading={reject.isPending}>
                  Reject
                </Button>
              </Popconfirm>
            </Space>
          )}
        </Space>
      </Card>
    );
  };

  return (
    <>
      <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center',
                    justifyContent: 'space-between', gap: 12, marginBottom: 12 }}>
        <Title level={3} style={{ margin: 0 }}>Approvals</Title>
        <Space size={8}>
          <Text type="secondary" style={{ fontSize: 13 }}>Filter:</Text>
          <Select
            value={filter}
            onChange={v => setFilter(v)}
            style={{ minWidth: 180 }}
            options={[
              { value: 'pending',  label: 'Pending' },
              { value: 'approved', label: 'Approved' },
              { value: 'rejected', label: 'Rejected' },
            ]}
          />
          <Tag color="default" style={{ fontSize: 11 }}>
            {filtered.length} {filtered.length === 1 ? 'item' : 'items'}
          </Tag>
        </Space>
      </div>

      {agentIdFilter && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={
            <span>
              Filtered to agent:{' '}
              <Text strong>
                {filterAgent?.name || agentIdFilter}
                {filterAgent?.agent_code ? ` (${filterAgent.agent_code})` : ''}
              </Text>
            </span>
          }
          action={
            <Button
              size="small"
              onClick={() => {
                const next = new URLSearchParams(searchParams);
                next.delete('agent_id');
                setSearchParams(next);
              }}
            >
              Clear
            </Button>
          }
        />
      )}

      {/* Pending approvals — large cards with full context */}
      <List
        grid={{ gutter: 16, xs: 1, sm: 1, md: 2, lg: 2, xl: 2 }}
        loading={isLoading}
        dataSource={pending}
        locale={{ emptyText: 'No pending approvals' }}
        renderItem={(item: Approval) => (
          <List.Item>{renderCard(item, true)}</List.Item>
        )}
      />

      {/* Resolved approvals */}
      {resolved.length > 0 && (
        <Collapse style={{ marginTop: 24 }} defaultActiveKey={['history']} items={[{
          key: 'history',
          label: `Resolved Approvals (${resolved.length})`,
          children: (
            <List
              grid={{ gutter: 12, xs: 1, sm: 1, md: 2, lg: 2, xl: 3 }}
              dataSource={resolved}
              renderItem={(item: Approval) => (
                <List.Item>{renderCard(item, false)}</List.Item>
              )}
            />
          ),
        }]} />
      )}
    </>
  );
}
