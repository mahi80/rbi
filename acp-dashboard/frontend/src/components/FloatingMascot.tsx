/**
 * FloatingMascot — always-visible friendly character in bottom-right corner.
 * Subscribes to WebSocket event stream and reacts to governance events:
 *   - Idle (green) when all systems healthy
 *   - Active (blue) during normal agent activity
 *   - Alert (yellow) when approval needed or budget soft-limit
 *   - Critical (red) when agent blocked / killed / paused
 *   - Celebrating (purple) right after approval granted
 *
 * Click navigates to the relevant page for the last significant event:
 *   approval_created -> /approvals
 *   agent_alert:killed/paused -> /agents/{id}/monitor
 *   agent_alert:over_budget -> /cost
 *   otherwise -> /governance-map
 */
import { useMemo, useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useWebSocketStore } from '../store/useWebSocket';

type MascotState = 'idle' | 'active' | 'alert' | 'critical' | 'celebrating';

interface StateVisual {
  color: string;
  glow: string;
  tooltip: string;
  mouthPath: string;       // SVG path for the mouth
  eyes: 'normal' | 'wide' | 'happy' | 'dead';
  shake?: boolean;
  bounce?: boolean;
}

const STATE_VISUALS: Record<MascotState, StateVisual> = {
  idle:        { color: '#22c55e', glow: '#22c55e44', tooltip: 'All systems healthy', mouthPath: 'M 28 52 Q 40 54 52 52', eyes: 'normal' },
  active:      { color: '#6366f1', glow: '#6366f144', tooltip: 'Agents running', mouthPath: 'M 28 52 Q 40 56 52 52', eyes: 'normal' },
  alert:       { color: '#eab308', glow: '#eab30844', tooltip: 'Approval needed', mouthPath: 'M 28 54 Q 40 50 52 54', eyes: 'wide' },
  critical:    { color: '#ef4444', glow: '#ef444466', tooltip: 'Agent blocked!', mouthPath: 'M 28 55 Q 40 47 52 55', eyes: 'dead', shake: true },
  celebrating: { color: '#a855f7', glow: '#a855f744', tooltip: 'Approval granted', mouthPath: 'M 26 50 Q 40 60 54 50', eyes: 'happy', bounce: true },
};

const STYLE_ID = 'mascot-keyframes';
function ensureStyles() {
  if (document.getElementById(STYLE_ID)) return;
  const el = document.createElement('style');
  el.id = STYLE_ID;
  el.textContent = `
@keyframes mascot-breathe { 0%,100% { transform: scale(1); } 50% { transform: scale(1.04); } }
@keyframes mascot-wiggle  { 0%,100% { transform: rotate(-4deg); } 50% { transform: rotate(4deg); } }
@keyframes mascot-shake   { 0%,100%{transform:translateX(0)} 25%{transform:translateX(-3px)} 75%{transform:translateX(3px)} }
@keyframes mascot-bounce  { 0%,100% { transform: translateY(0); } 50% { transform: translateY(-8px); } }
@keyframes mascot-blink   { 0%,95%,100% { transform: scaleY(1); } 97% { transform: scaleY(0.1); } }
@keyframes mascot-pulse-ring {
  0%   { transform: scale(0.95); opacity: 0.7; }
  100% { transform: scale(1.4);  opacity: 0;   }
}
  `;
  document.head.appendChild(el);
}

// Decide mascot state from recent events + latest event details for click nav
function computeState(events: ReturnType<typeof useWebSocketStore.getState>['events']): {
  state: MascotState;
  lastSignificant: { type?: string; subtype?: string; agent_id?: string } | null;
} {
  // Look at last 10 events
  const recent = events.slice(-10);
  if (recent.length === 0) return { state: 'idle', lastSignificant: null };

  // Rank by severity (higher = more urgent)
  const severity: Record<string, number> = {
    critical: 4, alert: 3, celebrating: 2, active: 1, idle: 0,
  };

  let bestState: MascotState = 'idle';
  let bestTime = 0;
  let lastSig: { type?: string; subtype?: string; agent_id?: string } | null = null;

  const now = Date.now();
  for (const e of recent) {
    const eventTime = (e.timestamp || 0) * 1000;
    const ageSec = (now - eventTime) / 1000;
    if (ageSec > 30) continue; // stale

    let s: MascotState = 'idle';
    const data = (e.data || {}) as Record<string, unknown>;
    const subtype = typeof data.type === 'string' ? data.type : undefined;
    const agent_id = typeof data.agent_id === 'string' ? data.agent_id : undefined;

    if (e.type === 'agent_alert') {
      if (subtype === 'killed' || subtype === 'paused' || subtype === 'blocked') s = 'critical';
      else if (subtype === 'over_budget' || subtype === 'stopping') s = 'alert';
      else s = 'alert';
    } else if (e.type === 'approval_created') {
      s = 'alert';
    } else if (e.type === 'approval_resolved') {
      if ((data as { status?: string }).status === 'approved') s = 'celebrating';
      else s = 'alert';
    } else if (e.type === 'heartbeat' || e.type === 'pipeline_progress') {
      s = 'active';
    } else if (e.type === 'agent_registered') {
      s = 'celebrating';
    }

    if (severity[s] > severity[bestState] || (severity[s] === severity[bestState] && eventTime > bestTime)) {
      bestState = s;
      bestTime = eventTime;
      if (severity[s] >= severity.alert) {
        lastSig = { type: e.type, subtype, agent_id };
      }
    }
  }

  return { state: bestState, lastSignificant: lastSig };
}

export default function FloatingMascot() {
  const navigate = useNavigate();
  const events = useWebSocketStore(s => s.events);
  const pendingApprovals = useWebSocketStore(s => s.pendingApprovals);
  const connected = useWebSocketStore(s => s.connected);
  const [hovered, setHovered] = useState(false);

  useEffect(() => { ensureStyles(); }, []);

  const { state, lastSignificant } = useMemo(() => computeState(events), [events]);
  const visual = STATE_VISUALS[state];

  const onClick = () => {
    if (!lastSignificant) { navigate('/governance-map'); return; }
    const { type, subtype, agent_id } = lastSignificant;
    if (type === 'approval_created') navigate('/approvals');
    else if (type === 'agent_alert' && (subtype === 'killed' || subtype === 'paused') && agent_id) {
      navigate(`/agents/${agent_id}/monitor`);
    } else if (type === 'agent_alert' && subtype === 'over_budget') navigate('/cost');
    else if (type === 'agent_alert') navigate('/governance-map');
    else navigate('/governance-map');
  };

  // Animation based on state
  const animation = state === 'critical' ? 'mascot-shake 0.3s ease-in-out infinite'
    : state === 'celebrating' ? 'mascot-bounce 0.6s ease-in-out infinite'
    : state === 'alert' ? 'mascot-wiggle 0.8s ease-in-out infinite'
    : 'mascot-breathe 3s ease-in-out infinite';

  // Eyes SVG based on expression
  const renderEyes = () => {
    switch (visual.eyes) {
      case 'dead':
        // X eyes
        return (
          <>
            <g transform="translate(27 35)" stroke="#0f1117" strokeWidth="2" strokeLinecap="round" fill="none">
              <line x1="-3" y1="-3" x2="3" y2="3" />
              <line x1="-3" y1="3" x2="3" y2="-3" />
            </g>
            <g transform="translate(53 35)" stroke="#0f1117" strokeWidth="2" strokeLinecap="round" fill="none">
              <line x1="-3" y1="-3" x2="3" y2="3" />
              <line x1="-3" y1="3" x2="3" y2="-3" />
            </g>
          </>
        );
      case 'happy':
        // Curved happy eyes (upside-down U)
        return (
          <>
            <path d="M 23 37 Q 27 32 31 37" fill="none" stroke="#0f1117" strokeWidth="2" strokeLinecap="round" />
            <path d="M 49 37 Q 53 32 57 37" fill="none" stroke="#0f1117" strokeWidth="2" strokeLinecap="round" />
          </>
        );
      case 'wide':
        // Wide startled eyes
        return (
          <>
            <circle cx="27" cy="35" r="5" fill="#fff" stroke="#0f1117" strokeWidth="1.5" />
            <circle cx="27" cy="36" r="2" fill="#0f1117" />
            <circle cx="53" cy="35" r="5" fill="#fff" stroke="#0f1117" strokeWidth="1.5" />
            <circle cx="53" cy="36" r="2" fill="#0f1117" />
          </>
        );
      default:
        // Normal blinking eyes
        return (
          <>
            <ellipse cx="27" cy="35" rx="3" ry="4" fill="#0f1117"
              style={{ animation: 'mascot-blink 4s ease-in-out infinite', transformOrigin: '27px 35px' }} />
            <ellipse cx="53" cy="35" rx="3" ry="4" fill="#0f1117"
              style={{ animation: 'mascot-blink 4s ease-in-out infinite 0.1s', transformOrigin: '53px 35px' }} />
          </>
        );
    }
  };

  return (
    <div
      style={{
        position: 'fixed',
        bottom: 24,
        right: 24,
        zIndex: 1000,
        cursor: 'pointer',
        userSelect: 'none',
      }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onClick={onClick}
      role="button"
      aria-label={visual.tooltip}
    >
      {/* Pulse ring on critical/alert */}
      {(state === 'critical' || state === 'alert') && (
        <div style={{
          position: 'absolute',
          inset: 0,
          borderRadius: '50%',
          border: `2px solid ${visual.color}`,
          animation: 'mascot-pulse-ring 1.2s ease-out infinite',
          pointerEvents: 'none',
        }} />
      )}

      {/* Main mascot body */}
      <div style={{
        width: 80, height: 80,
        borderRadius: '50%',
        background: `radial-gradient(circle at 30% 30%, ${visual.color}, ${visual.color}dd)`,
        boxShadow: `0 4px 16px ${visual.glow}, 0 0 0 3px rgba(255,255,255,0.1), inset -4px -4px 8px rgba(0,0,0,0.15)`,
        animation,
        position: 'relative',
        transition: 'transform 0.2s',
        transform: hovered ? 'scale(1.1)' : undefined,
      }}>
        {/* Antenna */}
        <div style={{
          position: 'absolute',
          top: -10, left: '50%', marginLeft: -1,
          width: 2, height: 10,
          background: visual.color, opacity: 0.7,
        }} />
        <div style={{
          position: 'absolute',
          top: -14, left: '50%', marginLeft: -4,
          width: 8, height: 8,
          background: visual.color,
          borderRadius: '50%',
          boxShadow: `0 0 8px ${visual.color}`,
        }} />

        <svg width="80" height="80" viewBox="0 0 80 80">
          {renderEyes()}
          <path d={visual.mouthPath} fill="none" stroke="#0f1117" strokeWidth="2.5" strokeLinecap="round" />
          {/* Cheek blush */}
          <circle cx="18" cy="45" r="3" fill="#fff" opacity="0.3" />
          <circle cx="62" cy="45" r="3" fill="#fff" opacity="0.3" />
        </svg>

        {/* Pending approvals badge */}
        {pendingApprovals > 0 && (
          <div style={{
            position: 'absolute',
            top: -6, right: -6,
            background: '#ef4444',
            color: '#fff',
            minWidth: 22, height: 22,
            padding: '0 6px',
            borderRadius: 11,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontSize: 11, fontWeight: 700,
            border: '2px solid #fff',
            boxShadow: '0 2px 6px rgba(0,0,0,0.25)',
          }}>
            {pendingApprovals > 99 ? '99+' : pendingApprovals}
          </div>
        )}

        {/* Connection indicator (small dot bottom-right) */}
        <div style={{
          position: 'absolute',
          bottom: 2, right: 2,
          width: 10, height: 10,
          borderRadius: '50%',
          background: connected ? '#22c55e' : '#6b7280',
          border: '2px solid #fff',
          boxShadow: '0 1px 3px rgba(0,0,0,0.3)',
        }} />
      </div>

      {/* Tooltip */}
      {hovered && (
        <div style={{
          position: 'absolute',
          bottom: 90, right: 0,
          background: 'rgba(15,17,23,0.95)',
          color: '#fff',
          padding: '8px 14px',
          borderRadius: 8,
          fontSize: 12,
          fontWeight: 600,
          whiteSpace: 'nowrap',
          boxShadow: '0 4px 16px rgba(0,0,0,0.3)',
          border: `1px solid ${visual.color}`,
          fontFamily: '-apple-system, BlinkMacSystemFont, sans-serif',
        }}>
          {visual.tooltip}
          {lastSignificant && (
            <div style={{ fontSize: 10, opacity: 0.7, fontWeight: 400, marginTop: 2 }}>
              Click to view →
            </div>
          )}
        </div>
      )}
    </div>
  );
}
