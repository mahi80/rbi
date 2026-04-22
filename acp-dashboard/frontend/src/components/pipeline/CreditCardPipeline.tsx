/**
 * CreditCardPipeline — horizontal 7-stage underwriting pipeline
 * visualization with animated flow, control badges, and scenario
 * playback. Works standalone on /simulation and inline on the
 * onboarding form (compact mode).
 */
import { useMemo, useEffect } from 'react';
import { Tag, Tooltip } from 'antd';
import {
  CANNED_STAGES, CTRL, usePipelineStore,
  riskScore, riskLabel, type GovernanceConfig, type StageStatus, type ControlHeat,
  type PipelineStage,
} from './pipelineStore';

/* ── CSS keyframes (injected once) ── */
const STYLE_ID = 'pipeline-keyframes';
function ensureStyles() {
  if (document.getElementById(STYLE_ID)) return;
  const el = document.createElement('style');
  el.id = STYLE_ID;
  el.textContent = `
@keyframes pp-flow {
  0%   { stroke-dashoffset: 24; }
  100% { stroke-dashoffset: 0; }
}
@keyframes pp-pulse {
  0%, 100% { box-shadow: 0 0 8px 2px var(--glow); }
  50%      { box-shadow: 0 0 20px 6px var(--glow); }
}
@keyframes pp-packet {
  0%   { left: 0%; opacity: 0; }
  5%   { opacity: 1; }
  95%  { opacity: 1; }
  100% { left: 100%; opacity: 0; }
}
@keyframes pp-ring {
  0%   { transform: scale(1);   opacity: 0.6; }
  100% { transform: scale(1.8); opacity: 0; }
}
@keyframes pp-shimmer {
  0%   { background-position: -200% center; }
  100% { background-position: 200% center; }
}
  `;
  document.head.appendChild(el);
}

/* ── Status colors ── */
const STATUS_COLOR: Record<StageStatus, string> = {
  pending:    '#374151',
  processing: '#6366f1',
  passed:     '#22c55e',
  blocked:    '#ef4444',
  warning:    '#eab308',
};

const HEAT_COLOR: Record<ControlHeat, string> = {
  idle:     '#4b5563',
  active:   '#6366f1',
  firing:   '#eab308',
  blocking: '#ef4444',
};

/* ── Helper: render a single stage card ── */
function StageCard({ idx, compact, stages }: { idx: number; compact?: boolean; stages: PipelineStage[] }) {
  const stage = stages[idx];
  const status = usePipelineStore(s => s.stages[stage.id]);
  const controls = usePipelineStore(s => s.controls);
  const activeIdx = usePipelineStore(s => s.activeIdx);
  const isActive = activeIdx === idx;

  const color = STATUS_COLOR[status];
  const h = compact ? 90 : 116;
  const w = compact ? 95 : 124;

  return (
    <div style={{
      position: 'relative',
      width: w, minWidth: w, height: h,
      background: isActive
        ? `linear-gradient(135deg, ${color}22 0%, ${color}08 100%)`
        : 'rgba(17,19,27,0.85)',
      border: `1.5px solid ${isActive ? color : '#1f2937'}`,
      borderRadius: 12,
      display: 'flex', flexDirection: 'column', alignItems: 'center',
      justifyContent: 'center', gap: compact ? 4 : 6,
      transition: 'all 0.4s ease',
      ...(isActive ? { '--glow': color, animation: 'pp-pulse 1.5s ease-in-out infinite' } as any : {}),
    }}>
      {/* Ring animation on active */}
      {isActive && status === 'processing' && (
        <div style={{
          position: 'absolute', inset: -6,
          border: `2px solid ${color}`,
          borderRadius: 16,
          animation: 'pp-ring 1.2s ease-out infinite',
          pointerEvents: 'none',
        }} />
      )}

      {/* Stage number badge */}
      <div style={{
        position: 'absolute', top: -8, left: -8,
        width: 22, height: 22, borderRadius: '50%',
        background: status === 'passed' ? '#22c55e' : status === 'blocked' ? '#ef4444' : '#1f2937',
        border: `1.5px solid ${color}`,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        fontSize: 10, fontWeight: 700, color: '#e2e5ed',
        transition: 'all 0.3s',
      }}>
        {status === 'passed' ? '\u2713' : status === 'blocked' ? '\u2717' : idx + 1}
      </div>

      {/* Icon */}
      <span style={{ fontSize: compact ? 18 : 22, lineHeight: 1 }}>{stage.icon}</span>

      {/* Name */}
      <span style={{
        fontSize: compact ? 9 : 11, fontWeight: 600, color: '#e2e5ed',
        textAlign: 'center', lineHeight: 1.2, padding: '0 4px',
      }}>
        {stage.name}
      </span>

      {/* Control badges */}
      {!compact && (
        <div style={{
          display: 'flex', flexWrap: 'wrap', gap: 3,
          justifyContent: 'center', maxWidth: w - 16,
        }}>
          {stage.controls.map(q => {
            const heat = controls[q] || 'idle';
            return (
              <Tooltip
                key={q}
                title={
                  <span>
                    <b>{q}</b>: {CTRL[q]}
                    {(window as any).__acpReprobeHandler && (
                      <div style={{ fontSize: 10, opacity: 0.7, marginTop: 2 }}>click to re-probe</div>
                    )}
                  </span>
                }
                placement="bottom"
              >
                <div
                  onClick={(e) => {
                    e.stopPropagation();
                    const handler = (window as any).__acpReprobeHandler as
                      | ((stageId: string, q: string) => void)
                      | undefined;
                    if (handler) handler(stage.id, q);
                  }}
                  style={{
                    width: 8, height: 8, borderRadius: '50%',
                    background: HEAT_COLOR[heat],
                    transition: 'all 0.3s',
                    boxShadow: heat !== 'idle' ? `0 0 6px ${HEAT_COLOR[heat]}` : 'none',
                    cursor: (window as any).__acpReprobeHandler ? 'pointer' : 'default',
                  }}
                />
              </Tooltip>
            );
          })}
        </div>
      )}

      {/* Status label */}
      {status !== 'pending' && (
        <span style={{
          position: 'absolute', bottom: compact ? -14 : -16,
          fontSize: 9, fontWeight: 700, letterSpacing: 0.5,
          color, textTransform: 'uppercase',
          background: 'rgba(10,11,16,0.9)', padding: '1px 6px',
          borderRadius: 4,
        }}>
          {status === 'processing' ? 'ACTIVE' : status.toUpperCase()}
        </span>
      )}
    </div>
  );
}

/* ── Connector arrow between stages ── */
function Connector({ fromIdx, compact, stages }: { fromIdx: number; compact?: boolean; stages: PipelineStage[] }) {
  const fromStage = stages[fromIdx];
  const toStage = stages[fromIdx + 1];
  const fromStatus = usePipelineStore(s => s.stages[fromStage.id]);
  const toStatus = usePipelineStore(s => s.stages[toStage.id]);
  const activeIdx = usePipelineStore(s => s.activeIdx);

  const isLive = fromStatus === 'passed' || activeIdx === fromIdx + 1 || activeIdx === fromIdx;
  const isBlocked = fromStatus === 'blocked' || toStatus === 'blocked';
  const lineColor = isBlocked ? '#ef4444' : isLive ? '#6366f1' : '#1f2937';

  const w = compact ? 22 : 32;

  return (
    <div style={{
      width: w, minWidth: w, display: 'flex', alignItems: 'center',
      justifyContent: 'center', position: 'relative',
    }}>
      <svg width={w} height={20} viewBox={`0 0 ${w} 20`} style={{ overflow: 'visible' }}>
        <line
          x1={0} y1={10} x2={w} y2={10}
          stroke={lineColor}
          strokeWidth={2}
          strokeDasharray={isLive ? '6 6' : 'none'}
          style={isLive ? { animation: 'pp-flow 0.6s linear infinite' } : undefined}
        />
        {/* Arrowhead */}
        <polygon
          points={`${w - 6},5 ${w},10 ${w - 6},15`}
          fill={lineColor}
        />
      </svg>

      {/* Animated packet */}
      {isLive && !isBlocked && activeIdx === fromIdx + 1 && (
        <div style={{
          position: 'absolute', top: '50%', transform: 'translateY(-50%)',
          width: 8, height: 8, borderRadius: '50%',
          background: '#6366f1',
          boxShadow: '0 0 12px #6366f1',
          animation: 'pp-packet 0.9s ease-in-out forwards',
        }} />
      )}
    </div>
  );
}

/* ── Risk gauge ── */
export function RiskGauge({ config, size = 80 }: { config: GovernanceConfig; size?: number }) {
  const score = riskScore(config);
  const { text, color } = riskLabel(score);
  const pct = score / 100;
  const r = (size - 10) / 2;
  const circ = Math.PI * r; // half circle
  const offset = circ * (1 - pct);

  return (
    <div style={{ textAlign: 'center', width: size }}>
      <svg width={size} height={size / 2 + 10} viewBox={`0 0 ${size} ${size / 2 + 10}`}>
        {/* Background arc */}
        <path
          d={`M 5 ${size / 2 + 5} A ${r} ${r} 0 0 1 ${size - 5} ${size / 2 + 5}`}
          fill="none" stroke="#1f2937" strokeWidth={6} strokeLinecap="round"
        />
        {/* Score arc */}
        <path
          d={`M 5 ${size / 2 + 5} A ${r} ${r} 0 0 1 ${size - 5} ${size / 2 + 5}`}
          fill="none" stroke={color} strokeWidth={6} strokeLinecap="round"
          strokeDasharray={circ}
          strokeDashoffset={offset}
          style={{ transition: 'stroke-dashoffset 0.6s ease, stroke 0.3s' }}
        />
        {/* Score text */}
        <text x={size / 2} y={size / 2} textAnchor="middle"
          style={{ fill: color, fontSize: size / 3.5, fontWeight: 700, fontFamily: 'monospace' }}>
          {score}
        </text>
      </svg>
      <div style={{ fontSize: 11, fontWeight: 700, color, marginTop: -2, letterSpacing: 1 }}>
        {text}
      </div>
    </div>
  );
}

/* ── Main pipeline component ── */

interface PipelineProps {
  compact?: boolean;
  configOverride?: GovernanceConfig;
  stagesOverride?: PipelineStage[];
}

export default function CreditCardPipeline({ compact, configOverride, stagesOverride }: PipelineProps) {
  useEffect(() => { ensureStyles(); }, []);

  const storeConfig = usePipelineStore(s => s.config);
  const setConfig = usePipelineStore(s => s.setConfig);
  const message = usePipelineStore(s => s.message);
  const mode = usePipelineStore(s => s.mode);
  const dynamicStages = usePipelineStore(s => s.dynamicStages);
  const stages: PipelineStage[] =
    stagesOverride ??
    (mode === 'agent' && dynamicStages.length > 0 ? dynamicStages : CANNED_STAGES);

  // Sync external config into store
  useEffect(() => {
    if (configOverride) setConfig(configOverride);
  }, [configOverride, setConfig]);

  const config = configOverride || storeConfig;
  const score = useMemo(() => riskScore(config), [config]);
  const { text: riskText, color: riskColor } = useMemo(() => riskLabel(score), [score]);

  return (
    <div style={{
      width: '100%',
      padding: compact ? '12px 8px' : '20px 16px',
      background: compact ? 'rgba(10,11,16,0.6)' : 'transparent',
      borderRadius: compact ? 12 : 0,
      border: compact ? '1px solid #1f2937' : 'none',
    }}>
      {/* Compact header */}
      {compact && (
        <div style={{
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
          marginBottom: 12, padding: '0 4px',
        }}>
          <span style={{ fontSize: 11, fontWeight: 600, color: '#9ca3af', textTransform: 'uppercase', letterSpacing: 1 }}>
            Underwriting Pipeline Preview
          </span>
          <Tag color={riskColor} style={{ margin: 0, fontSize: 10, fontWeight: 700, borderColor: riskColor, background: `${riskColor}15` }}>
            RISK: {score} ({riskText})
          </Tag>
        </div>
      )}

      {/* Pipeline stages row */}
      <div style={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 0,
        overflowX: 'auto',
        padding: compact ? '8px 0 20px' : '16px 0 28px',
      }}>
        {stages.map((_, i) => (
          <div key={stages[i].id} style={{ display: 'flex', alignItems: 'center' }}>
            <StageCard idx={i} compact={compact} stages={stages} />
            {i < stages.length - 1 && <Connector fromIdx={i} compact={compact} stages={stages} />}
          </div>
        ))}
      </div>

      {/* Message bar (full mode only) */}
      {!compact && (
        <div style={{
          fontFamily: 'monospace', fontSize: 13, color: '#9ca3af',
          minHeight: 20, textAlign: 'center', padding: '0 16px',
          marginTop: 8,
        }}>
          {message}
        </div>
      )}
    </div>
  );
}
