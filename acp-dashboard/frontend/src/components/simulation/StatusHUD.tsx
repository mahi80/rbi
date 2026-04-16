/**
 * StatusHUD — Ant Design overlay panel with scenario buttons, live
 * metrics, and agent state displayed over the 3D Canvas.
 */
import { Button, Card, Tag, Space, Statistic, Row, Col } from 'antd';
import {
  PlayCircleOutlined,
  StopOutlined,
  WarningOutlined,
  ThunderboltOutlined,
  ExperimentOutlined,
} from '@ant-design/icons';
import { useSimStore } from './ScenarioController';
import type { AgentState, ScenarioName } from './ScenarioController';

const STATE_COLORS: Record<AgentState, string> = {
  idle: 'default',
  running: 'green',
  paused: 'gold',
  blocked: 'red',
  killed: 'volcano',
};

export default function StatusHUD() {
  const {
    agentState,
    iterations,
    cost,
    tokens,
    scenario,
    message,
    isRunning,
    runScenario,
    reset,
  } = useSimStore();

  const run = (name: ScenarioName) => {
    if (isRunning) return;
    runScenario(name);
  };

  return (
    <div
      style={{
        position: 'absolute',
        top: 0,
        left: 0,
        right: 0,
        bottom: 0,
        pointerEvents: 'none',
        zIndex: 10,
      }}
    >
      {/* Top bar — title + agent state */}
      <div
        style={{
          pointerEvents: 'auto',
          padding: '12px 20px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          background: 'rgba(15, 17, 23, 0.8)',
          backdropFilter: 'blur(8px)',
          borderBottom: '1px solid rgba(99, 102, 241, 0.2)',
        }}
      >
        <Space align="center" size={12}>
          <ExperimentOutlined style={{ fontSize: 18, color: '#6366f1' }} />
          <span style={{ fontSize: 16, fontWeight: 600, color: '#e2e5ed' }}>
            Governance Simulation
          </span>
          <Tag color="blue">32 CONTROLS</Tag>
          <Tag color={STATE_COLORS[agentState]}>{agentState.toUpperCase()}</Tag>
        </Space>

        {/* Metrics */}
        <Space size={24}>
          <Statistic
            title="Iterations"
            value={iterations}
            valueStyle={{ color: '#e2e5ed', fontSize: 18 }}
            style={{ textAlign: 'center' }}
          />
          <Statistic
            title="Cost"
            prefix="$"
            value={cost}
            precision={2}
            valueStyle={{
              color: cost > 5 ? '#ef4444' : cost > 4 ? '#eab308' : '#22c55e',
              fontSize: 18,
            }}
            style={{ textAlign: 'center' }}
          />
          <Statistic
            title="Tokens"
            value={tokens}
            valueStyle={{ color: '#e2e5ed', fontSize: 18 }}
            style={{ textAlign: 'center' }}
          />
        </Space>
      </div>

      {/* Bottom panel — scenario buttons + message */}
      <div
        style={{
          pointerEvents: 'auto',
          position: 'absolute',
          bottom: 0,
          left: 0,
          right: 0,
          padding: '16px 20px',
          background: 'rgba(15, 17, 23, 0.85)',
          backdropFilter: 'blur(8px)',
          borderTop: '1px solid rgba(99, 102, 241, 0.2)',
        }}
      >
        {/* Message */}
        <div
          style={{
            color: '#9ca3af',
            fontSize: 13,
            marginBottom: 12,
            minHeight: 20,
            fontFamily: 'monospace',
          }}
        >
          {message}
        </div>

        {/* Scenario buttons */}
        <Row gutter={12}>
          <Col span={6}>
            <Button
              type="primary"
              icon={<PlayCircleOutlined />}
              block
              disabled={isRunning}
              onClick={() => run('normal')}
              style={{ background: '#22c55e', borderColor: '#22c55e' }}
            >
              Normal Run
            </Button>
          </Col>
          <Col span={6}>
            <Button
              type="primary"
              icon={<WarningOutlined />}
              block
              disabled={isRunning}
              onClick={() => run('pii')}
              style={{ background: '#ef4444', borderColor: '#ef4444' }}
            >
              PII Block
            </Button>
          </Col>
          <Col span={6}>
            <Button
              type="primary"
              icon={<StopOutlined />}
              block
              disabled={isRunning}
              onClick={() => run('budget')}
              style={{ background: '#eab308', borderColor: '#eab308', color: '#000' }}
            >
              Budget Exceeded
            </Button>
          </Col>
          <Col span={6}>
            <Button
              type="primary"
              danger
              icon={<ThunderboltOutlined />}
              block
              disabled={isRunning}
              onClick={() => run('kill')}
            >
              Kill Agent
            </Button>
          </Col>
        </Row>

        {isRunning && (
          <div style={{ textAlign: 'center', marginTop: 8 }}>
            <Button size="small" type="link" style={{ color: '#9ca3af' }} onClick={reset}>
              Reset
            </Button>
          </div>
        )}
      </div>

      {/* Legend — bottom right */}
      <div
        style={{
          position: 'absolute',
          bottom: 100,
          right: 20,
          pointerEvents: 'auto',
          background: 'rgba(15, 17, 23, 0.8)',
          borderRadius: 8,
          padding: '8px 12px',
          fontSize: 11,
          color: '#9ca3af',
          lineHeight: 1.8,
        }}
      >
        <div><span style={{ color: '#22c55e' }}>&#9679;</span> Safety ring (inner)</div>
        <div><span style={{ color: '#6366f1' }}>&#9679;</span> Compliance ring (middle)</div>
        <div><span style={{ color: '#06b6d4' }}>&#9679;</span> Monitor ring (outer)</div>
        <div style={{ marginTop: 4, fontSize: 10, color: '#6b7280' }}>Drag to rotate / scroll to zoom</div>
      </div>
    </div>
  );
}
