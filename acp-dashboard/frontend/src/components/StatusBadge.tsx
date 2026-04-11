import { Tag } from 'antd';

const statusColors: Record<string, string> = {
  running: 'green',
  active: 'green',
  idle: 'blue',
  stopped: 'default',
  degraded: 'orange',
  failed: 'red',
  pending: 'gold',
  approved: 'green',
  rejected: 'red',
  completed: 'cyan',
  partial: 'orange',
};

const riskColors: Record<string, string> = {
  LOW: 'green',
  MEDIUM: 'gold',
  HIGH: 'orange',
  CRITICAL: 'red',
};

export function StatusBadge({ status }: { status: string }) {
  return <Tag color={statusColors[status] || 'default'}>{status.toUpperCase()}</Tag>;
}

export function RiskBadge({ risk }: { risk: string }) {
  return <Tag color={riskColors[risk] || 'default'}>{risk}</Tag>;
}

export function TierBadge({ tier }: { tier: string }) {
  const color = tier === 'TIER_1' ? 'green' : tier === 'TIER_2' ? 'blue' : 'purple';
  return <Tag color={color}>{tier}</Tag>;
}

export function AllowedBadge({ allowed }: { allowed: boolean }) {
  return <Tag color={allowed ? 'green' : 'red'}>{allowed ? 'ALLOWED' : 'BLOCKED'}</Tag>;
}

export function SeverityBadge({ severity }: { severity: string }) {
  const color = severity === 'block' ? 'red' : severity === 'critical' ? 'orange' : 'gold';
  return <Tag color={color}>{severity.toUpperCase()}</Tag>;
}
