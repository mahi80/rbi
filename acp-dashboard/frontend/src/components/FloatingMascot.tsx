/**
 * FloatingMascot — Warden-style friendly character in bottom-right corner.
 * Subscribes to WebSocket event stream and reacts to governance events:
 *   - Idle (cyan)      — all systems healthy, gentle breathing
 *   - Active (blue)    — normal agent activity
 *   - Alert (yellow)   — approval needed or budget soft-limit
 *   - Critical (red)   — agent blocked / killed / paused
 *   - Celebrating (purple) — approval granted
 *
 * Click navigates to the relevant page for the last significant event.
 */
import { useMemo, useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useWebSocketStore } from '../store/useWebSocket';

type MascotState = 'idle' | 'active' | 'alert' | 'critical' | 'celebrating';
type EyeExpression = 'normal' | 'wide' | 'happy' | 'dead';

interface StateVisual {
  color: string;       // primary body color (dark base for gradient)
  highlight: string;   // glow color (bright cyan-like)
  tooltip: string;
  eyes: EyeExpression;
}

const STATE_VISUALS: Record<MascotState, StateVisual> = {
  idle:        { color: '#0ea5e9', highlight: '#67e8f9', tooltip: 'All systems healthy', eyes: 'normal' },
  active:      { color: '#6366f1', highlight: '#a5b4fc', tooltip: 'Agents running', eyes: 'normal' },
  alert:       { color: '#eab308', highlight: '#fde047', tooltip: 'Approval needed', eyes: 'wide' },
  critical:    { color: '#ef4444', highlight: '#fca5a5', tooltip: 'Agent blocked!', eyes: 'dead' },
  celebrating: { color: '#a855f7', highlight: '#d8b4fe', tooltip: 'Approval granted!', eyes: 'happy' },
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
@keyframes mascot-blink   { 0%,92%,100% { transform: scaleY(1); } 95% { transform: scaleY(0.1); } }
@keyframes mascot-pulse-ring {
  0%   { transform: scale(0.95); opacity: 0.7; }
  100% { transform: scale(1.5);  opacity: 0;   }
}
@keyframes mascot-glow-inner {
  0%,100% { opacity: 0.5; }
  50%     { opacity: 0.9; }
}
  `;
  document.head.appendChild(el);
}

function computeState(events: ReturnType<typeof useWebSocketStore.getState>['events']): {
  state: MascotState;
  lastSignificant: { type?: string; subtype?: string; agent_id?: string } | null;
} {
  const recent = events.slice(-10);
  if (recent.length === 0) return { state: 'idle', lastSignificant: null };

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
    if (ageSec > 30) continue;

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

  const animation = state === 'critical' ? 'mascot-shake 0.3s ease-in-out infinite'
    : state === 'celebrating' ? 'mascot-bounce 0.6s ease-in-out infinite'
    : state === 'alert' ? 'mascot-wiggle 0.8s ease-in-out infinite'
    : 'mascot-breathe 3s ease-in-out infinite';

  // Eyes based on expression
  const renderEyes = () => {
    switch (visual.eyes) {
      case 'dead':
        // X eyes
        return (
          <>
            <g transform="translate(38 52)" stroke="#0a0b10" strokeWidth="3" strokeLinecap="round">
              <line x1="-5" y1="-5" x2="5" y2="5" />
              <line x1="-5" y1="5" x2="5" y2="-5" />
            </g>
            <g transform="translate(82 52)" stroke="#0a0b10" strokeWidth="3" strokeLinecap="round">
              <line x1="-5" y1="-5" x2="5" y2="5" />
              <line x1="-5" y1="5" x2="5" y2="-5" />
            </g>
          </>
        );
      case 'happy':
        // Curved ^ ^ happy eyes
        return (
          <>
            <path d="M 32 55 Q 38 46 44 55" fill="none" stroke="#0a0b10" strokeWidth="3" strokeLinecap="round" />
            <path d="M 76 55 Q 82 46 88 55" fill="none" stroke="#0a0b10" strokeWidth="3" strokeLinecap="round" />
          </>
        );
      case 'wide':
        // Big startled eyes
        return (
          <>
            <circle cx="38" cy="52" r="9" fill="#fff" stroke="#0a0b10" strokeWidth="2" />
            <circle cx="39" cy="52" r="4" fill="#0a0b10" />
            <circle cx="82" cy="52" r="9" fill="#fff" stroke="#0a0b10" strokeWidth="2" />
            <circle cx="83" cy="52" r="4" fill="#0a0b10" />
          </>
        );
      default:
        // Normal big round eyes (Warden-style) with blink animation
        return (
          <>
            <ellipse cx="38" cy="52" rx="7" ry="8" fill="#fff" />
            <circle cx="39" cy="53" r="3.5" fill="#0a0b10"
              style={{ animation: 'mascot-blink 5s ease-in-out infinite', transformOrigin: '39px 53px' }} />
            <circle cx="40" cy="50.5" r="1.2" fill="#fff" />

            <ellipse cx="82" cy="52" rx="7" ry="8" fill="#fff" />
            <circle cx="83" cy="53" r="3.5" fill="#0a0b10"
              style={{ animation: 'mascot-blink 5s ease-in-out infinite 0.15s', transformOrigin: '83px 53px' }} />
            <circle cx="84" cy="50.5" r="1.2" fill="#fff" />
          </>
        );
    }
  };

  // Mouth based on state
  const renderMouth = () => {
    if (state === 'critical') {
      // Sad / concerned wavy mouth
      return <path d="M 52 75 Q 60 70 68 75" fill="none" stroke="#0a0b10" strokeWidth="3" strokeLinecap="round" />;
    }
    if (state === 'celebrating') {
      // Big smile
      return <path d="M 48 72 Q 60 84 72 72" fill="none" stroke="#0a0b10" strokeWidth="3" strokeLinecap="round" />;
    }
    if (state === 'alert') {
      // Small o mouth (surprised)
      return <ellipse cx="60" cy="75" rx="3" ry="4" fill="#0a0b10" />;
    }
    // Idle / active — small gentle smile
    return <path d="M 54 74 Q 60 78 66 74" fill="none" stroke="#0a0b10" strokeWidth="2.5" strokeLinecap="round" />;
  };

  const uid = `mascot-${state}`;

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
          inset: -8,
          borderRadius: '50%',
          border: `2px solid ${visual.highlight}`,
          animation: 'mascot-pulse-ring 1.4s ease-out infinite',
          pointerEvents: 'none',
        }} />
      )}

      {/* Outer glow (always on) */}
      <div style={{
        position: 'absolute',
        inset: -12,
        borderRadius: '50%',
        background: `radial-gradient(circle, ${visual.highlight}66 0%, ${visual.color}22 50%, transparent 70%)`,
        filter: 'blur(8px)',
        pointerEvents: 'none',
      }} />

      {/* Mascot SVG (Warden-style character) */}
      <div style={{
        width: 100, height: 110,
        position: 'relative',
        animation,
        transition: 'transform 0.2s',
        transform: hovered ? 'scale(1.1)' : undefined,
      }}>
        <svg width="120" height="130" viewBox="0 0 120 130" style={{ position: 'absolute', left: -10, top: -10, overflow: 'visible' }}>
          <defs>
            {/* Body gradient — lighter at top-left, darker at bottom-right */}
            <radialGradient id={`${uid}-body`} cx="35%" cy="30%" r="70%">
              <stop offset="0%" stopColor={visual.highlight} stopOpacity="1" />
              <stop offset="60%" stopColor={visual.color} stopOpacity="1" />
              <stop offset="100%" stopColor={visual.color} stopOpacity="0.9" />
            </radialGradient>
            {/* Ear gradient */}
            <linearGradient id={`${uid}-ear`} x1="0%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%" stopColor={visual.highlight} />
              <stop offset="100%" stopColor={visual.color} />
            </linearGradient>
            {/* Inner glow */}
            <radialGradient id={`${uid}-glow`} cx="50%" cy="50%" r="50%">
              <stop offset="0%" stopColor={visual.highlight} stopOpacity="0.6" />
              <stop offset="100%" stopColor={visual.highlight} stopOpacity="0" />
            </radialGradient>
          </defs>

          {/* Left ear (triangular antenna) */}
          <path
            d="M 32 18 L 26 2 L 44 16 Z"
            fill={`url(#${uid}-ear)`}
            opacity="0.95"
          />
          {/* Right ear */}
          <path
            d="M 88 18 L 94 2 L 76 16 Z"
            fill={`url(#${uid}-ear)`}
            opacity="0.95"
          />

          {/* Body — slightly teardrop (wider at middle) */}
          <ellipse
            cx="60" cy="65"
            rx="40" ry="42"
            fill={`url(#${uid}-body)`}
            stroke={visual.color}
            strokeWidth="0.5"
          />

          {/* Inner glow */}
          <ellipse
            cx="60" cy="65"
            rx="38" ry="40"
            fill={`url(#${uid}-glow)`}
            style={{ animation: 'mascot-glow-inner 2s ease-in-out infinite' }}
          />

          {/* Shiny highlight on top-left (gives 3D depth) */}
          <ellipse cx="42" cy="42" rx="14" ry="10" fill="#ffffff" opacity="0.25" />

          {/* Cheek blush */}
          <circle cx="28" cy="68" r="5" fill={visual.highlight} opacity="0.6" />
          <circle cx="92" cy="68" r="5" fill={visual.highlight} opacity="0.6" />

          {/* Face */}
          {renderEyes()}
          {renderMouth()}

          {/* Ground shadow */}
          <ellipse cx="60" cy="116" rx="30" ry="4" fill="#000" opacity="0.2" />
        </svg>

        {/* Pending approvals badge */}
        {pendingApprovals > 0 && (
          <div style={{
            position: 'absolute',
            top: 0, right: -4,
            background: '#ef4444',
            color: '#fff',
            minWidth: 22, height: 22,
            padding: '0 6px',
            borderRadius: 11,
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontSize: 11, fontWeight: 700,
            border: '2px solid #fff',
            boxShadow: '0 2px 6px rgba(0,0,0,0.3)',
            zIndex: 2,
          }}>
            {pendingApprovals > 99 ? '99+' : pendingApprovals}
          </div>
        )}

        {/* Connection indicator */}
        <div style={{
          position: 'absolute',
          bottom: 16, right: 8,
          width: 10, height: 10,
          borderRadius: '50%',
          background: connected ? '#22c55e' : '#6b7280',
          border: '2px solid rgba(255,255,255,0.9)',
          boxShadow: connected ? '0 0 6px #22c55e' : undefined,
          zIndex: 2,
        }} />
      </div>

      {/* Tooltip */}
      {hovered && (
        <div style={{
          position: 'absolute',
          bottom: 120, right: 0,
          background: 'rgba(15,17,23,0.95)',
          color: '#fff',
          padding: '10px 16px',
          borderRadius: 10,
          fontSize: 12,
          fontWeight: 600,
          whiteSpace: 'nowrap',
          boxShadow: '0 4px 20px rgba(0,0,0,0.4)',
          border: `1.5px solid ${visual.highlight}`,
          fontFamily: '-apple-system, BlinkMacSystemFont, sans-serif',
          backdropFilter: 'blur(8px)',
        }}>
          <span style={{ color: visual.highlight }}>●</span> {visual.tooltip}
          {lastSignificant && (
            <div style={{ fontSize: 10, opacity: 0.7, fontWeight: 400, marginTop: 4 }}>
              Click to view →
            </div>
          )}
        </div>
      )}
    </div>
  );
}
