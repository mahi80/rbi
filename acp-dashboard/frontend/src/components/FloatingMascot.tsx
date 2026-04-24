/**
 * FloatingMascot — Warden-style friendly character in bottom-right corner.
 * Acts as an at-a-glance traffic-light for system health:
 *   - OK (green, idle)      — all systems healthy, gentle breathing
 *   - Running (green, active) — normal agent activity, same green family
 *   - Warning (amber, alert) — pending approval, late heartbeat, soft limits
 *   - NOK (red, critical)   — agent killed/paused/blocked, license exceeded
 *   - Celebrating (purple)  — approval granted (transient, 3s)
 *
 * Signals combined with OR-priority (NOK > Warning > Celebrating > Running > OK):
 *   - Recent WebSocket events (last 30s)
 *   - pendingApprovals count from the WS store
 *   - WS connection status (disconnected → warning chip in tooltip)
 *
 * Click navigates to the relevant page for the last significant signal.
 */
import { useMemo, useState, useEffect, useCallback, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import { useWebSocketStore } from '../store/useWebSocket';
import { useAiMonitor } from '../api/hooks/useAiMonitor';
import MascotSpeechBubble from './MascotSpeechBubble';
import MascotChatPanel from './MascotChatPanel';
import type { AiQuickAction } from '../api/types';

const MASCOT_WIDTH = 110;
const MASCOT_HEIGHT = 110;
const POS_STORAGE_KEY = 'aegis_mascot_pos';
const CLICK_MAX_DIST = 6;  // px
const CLICK_MAX_MS = 250;

function defaultPosition() {
  if (typeof window === 'undefined') return { x: 100, y: 100 };
  return {
    x: window.innerWidth - MASCOT_WIDTH - 24,
    y: window.innerHeight - MASCOT_HEIGHT - 24,
  };
}

function loadPosition(): { x: number; y: number } {
  try {
    const raw = localStorage.getItem(POS_STORAGE_KEY);
    if (!raw) return defaultPosition();
    const parsed = JSON.parse(raw);
    if (typeof parsed?.x === 'number' && typeof parsed?.y === 'number') {
      return clampPosition(parsed);
    }
  } catch { /* noop */ }
  return defaultPosition();
}

function clampPosition(p: { x: number; y: number }) {
  if (typeof window === 'undefined') return p;
  const pad = 8;
  return {
    x: Math.max(pad, Math.min(p.x, window.innerWidth - MASCOT_WIDTH - pad)),
    y: Math.max(pad, Math.min(p.y, window.innerHeight - MASCOT_HEIGHT - pad)),
  };
}

type MascotState = 'idle' | 'active' | 'alert' | 'critical' | 'celebrating';
type EyeExpression = 'normal' | 'wide' | 'happy' | 'dead';

interface StateVisual {
  color: string;       // primary body color (dark base for gradient)
  highlight: string;   // glow color (bright cyan-like)
  tooltip: string;
  eyes: EyeExpression;
}

// Traffic-light palette: green / amber / red with matching eye expressions.
// Idle and active both use green so the user sees one consistent "OK" signal
// whether the system is quiescent or actively working — what matters is whether
// something is off, not whether something is happening.
const STATE_VISUALS: Record<MascotState, StateVisual> = {
  idle:        { color: '#16a34a', highlight: '#86efac', tooltip: 'All systems healthy', eyes: 'happy' },
  active:      { color: '#16a34a', highlight: '#4ade80', tooltip: 'Agents running — all healthy', eyes: 'normal' },
  alert:       { color: '#f59e0b', highlight: '#fcd34d', tooltip: 'Needs attention', eyes: 'wide' },
  critical:    { color: '#dc2626', highlight: '#fca5a5', tooltip: 'Something is off', eyes: 'dead' },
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
    } else if (e.type === 'control_fired') {
      const sev = String((data as { severity?: string }).severity || '').toUpperCase();
      if (sev === 'CRITICAL') s = 'critical';
      else if (sev === 'HIGH' || sev === 'MEDIUM') s = 'alert';
      else s = 'active';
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
  const [chatOpen, setChatOpen] = useState(false);

  // Draggable position (persists across reloads via localStorage)
  const [position, setPosition] = useState<{ x: number; y: number }>(() => loadPosition());
  const dragRef = useRef<{
    startX: number; startY: number;
    initialX: number; initialY: number;
    startedAt: number;
    didDrag: boolean;
  } | null>(null);

  // Keep position in bounds on window resize.
  useEffect(() => {
    const onResize = () => setPosition((p) => clampPosition(p));
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  // SLM-driven alert bubble (push mode)
  const { alert, loading: alertLoading, clear: clearAlert } = useAiMonitor(events);

  useEffect(() => { ensureStyles(); }, []);

  const { state: wsState } = useMemo(() => computeState(events), [events]);

  // Fold in non-event signals the traffic-light should also react to.
  const effectiveState: MascotState = useMemo(() => {
    // Disconnected WebSocket is a warning, but only if we haven't seen a
    // critical event recently — critical wins.
    if (wsState === 'critical') return 'critical';
    if (pendingApprovals > 0) return 'alert';
    if (!connected && wsState === 'idle') return 'alert';
    return wsState;
  }, [wsState, pendingApprovals, connected]);

  const state = effectiveState;
  const visual = STATE_VISUALS[state];

  // Pointer-based drag handlers. A short tap without movement opens the chat;
  // a real drag updates position + persists to localStorage and suppresses the
  // chat-open.
  const onPointerDown = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    if (e.button !== undefined && e.button !== 0) return; // primary button only
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
    dragRef.current = {
      startX: e.clientX, startY: e.clientY,
      initialX: position.x, initialY: position.y,
      startedAt: Date.now(),
      didDrag: false,
    };
  }, [position.x, position.y]);

  const onPointerMove = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    const d = dragRef.current;
    if (!d) return;
    const dx = e.clientX - d.startX;
    const dy = e.clientY - d.startY;
    if (!d.didDrag && Math.hypot(dx, dy) > CLICK_MAX_DIST) d.didDrag = true;
    if (d.didDrag) {
      setPosition(clampPosition({ x: d.initialX + dx, y: d.initialY + dy }));
    }
  }, []);

  const onPointerUp = useCallback((e: React.PointerEvent<HTMLDivElement>) => {
    const d = dragRef.current;
    dragRef.current = null;
    if (!d) return;
    (e.currentTarget as HTMLElement).releasePointerCapture?.(e.pointerId);
    const elapsed = Date.now() - d.startedAt;
    if (!d.didDrag && elapsed < CLICK_MAX_MS) {
      setChatOpen(true);
      return;
    }
    if (d.didDrag) {
      try { localStorage.setItem(POS_STORAGE_KEY, JSON.stringify(position)); } catch { /* noop */ }
    }
  }, [position]);

  const handleQuickAction = useCallback((a: AiQuickAction) => {
    if (a.href) {
      // Backend routes (e.g. /api/reports/...) should open in a new tab; SPA
      // routes navigate in-app.
      if (a.href.startsWith('/api/')) {
        window.open(a.href, '_blank', 'noopener,noreferrer');
      } else {
        navigate(a.href);
      }
      clearAlert();
      return;
    }
    if (a.action === 'kill_agent' && a.agent_id) {
      navigate(`/agents/${a.agent_id}/monitor`);
      clearAlert();
      return;
    }
    clearAlert();
  }, [navigate, clearAlert]);

  const animation = state === 'critical' ? 'mascot-shake 0.3s ease-in-out infinite'
    : state === 'celebrating' ? 'mascot-bounce 0.6s ease-in-out infinite'
    : state === 'alert' ? 'mascot-wiggle 0.8s ease-in-out infinite'
    : 'mascot-breathe 3s ease-in-out infinite';

  // Eyes based on expression — Warden-style solid black ovals (no whites/highlights)
  const renderEyes = () => {
    switch (visual.eyes) {
      case 'dead':
        return (
          <>
            <g transform="translate(44 55)" stroke="#0a0b10" strokeWidth="3.5" strokeLinecap="round">
              <line x1="-5" y1="-5" x2="5" y2="5" />
              <line x1="-5" y1="5" x2="5" y2="-5" />
            </g>
            <g transform="translate(76 55)" stroke="#0a0b10" strokeWidth="3.5" strokeLinecap="round">
              <line x1="-5" y1="-5" x2="5" y2="5" />
              <line x1="-5" y1="5" x2="5" y2="-5" />
            </g>
          </>
        );
      case 'happy':
        // Curved ^ ^ happy eyes
        return (
          <>
            <path d="M 38 58 Q 44 48 50 58" fill="none" stroke="#0a0b10" strokeWidth="4" strokeLinecap="round" />
            <path d="M 70 58 Q 76 48 82 58" fill="none" stroke="#0a0b10" strokeWidth="4" strokeLinecap="round" />
          </>
        );
      case 'wide':
        // Big startled eyes (bigger solid ovals)
        return (
          <>
            <ellipse cx="44" cy="55" rx="7" ry="9" fill="#0a0b10" />
            <ellipse cx="76" cy="55" rx="7" ry="9" fill="#0a0b10" />
          </>
        );
      default:
        // Normal Warden-style: solid black rounded ovals, gentle blink
        return (
          <>
            <ellipse cx="44" cy="55" rx="5" ry="7" fill="#0a0b10"
              style={{ animation: 'mascot-blink 5s ease-in-out infinite', transformOrigin: '44px 55px' }} />
            <ellipse cx="76" cy="55" rx="5" ry="7" fill="#0a0b10"
              style={{ animation: 'mascot-blink 5s ease-in-out infinite 0.15s', transformOrigin: '76px 55px' }} />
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
    <>
    {/* SLM alert bubble (push mode) */}
    <MascotSpeechBubble
      alert={alert}
      loading={alertLoading}
      onDismiss={clearAlert}
      onQuickAction={handleQuickAction}
    />

    {/* Chat panel (pull mode) — anchored to current mascot position */}
    <MascotChatPanel
      open={chatOpen}
      anchor={position}
      onClose={() => setChatOpen(false)}
    />

    <div
      style={{
        position: 'fixed',
        left: position.x,
        top: position.y,
        zIndex: 1000,
        cursor: dragRef.current?.didDrag ? 'grabbing' : 'grab',
        userSelect: 'none',
        touchAction: 'none',
      }}
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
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

      {/* Outer glow halo (big, blurred, always on) */}
      <div style={{
        position: 'absolute',
        inset: -24,
        borderRadius: '50%',
        background: `radial-gradient(circle, ${visual.highlight}88 0%, ${visual.color}44 40%, transparent 75%)`,
        filter: 'blur(16px)',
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
            {/* Ambient glow — state-tinted halo behind the helmet */}
            <radialGradient id={`${uid}-glow`} cx="50%" cy="45%" r="60%">
              <stop offset="0%" stopColor={visual.highlight} stopOpacity="0.55" />
              <stop offset="50%" stopColor={visual.highlight} stopOpacity="0.18" />
              <stop offset="100%" stopColor={visual.highlight} stopOpacity="0" />
            </radialGradient>
            {/* Helmet glass — state-tinted with bright rim on top-left */}
            <radialGradient id={`${uid}-helmet`} cx="30%" cy="25%" r="75%">
              <stop offset="0%"   stopColor="#ffffff" stopOpacity="0.55" />
              <stop offset="35%"  stopColor={visual.highlight} stopOpacity="0.22" />
              <stop offset="100%" stopColor={visual.color} stopOpacity="0.32" />
            </radialGradient>
            {/* Spacesuit body gradient */}
            <linearGradient id={`${uid}-suit`} x1="0%" y1="0%" x2="0%" y2="100%">
              <stop offset="0%"   stopColor="#f3f4f6" />
              <stop offset="100%" stopColor="#cbd5e1" />
            </linearGradient>
          </defs>

          {/* Ambient halo (pulses subtly) */}
          <circle
            cx="60" cy="58" r="52"
            fill={`url(#${uid}-glow)`}
            style={{ animation: 'mascot-glow-inner 2s ease-in-out infinite' }}
          />

          {/* Spacesuit collar (chest/shoulders) */}
          <path
            d="M 22 108 Q 60 94 98 108 L 100 120 Q 60 128 20 120 Z"
            fill={`url(#${uid}-suit)`}
            stroke="#94a3b8" strokeWidth="1"
          />
          {/* Chest control panel (little rectangle with a state-colored LED) */}
          <rect x="48" y="102" width="24" height="10" rx="2"
            fill="#4b5563" stroke="#1f2937" strokeWidth="0.8" />
          <circle cx="54" cy="107" r="1.5" fill={visual.highlight} />
          <circle cx="60" cy="107" r="1.5" fill="#fbbf24" />
          <circle cx="66" cy="107" r="1.5" fill="#22d3ee" />

          {/* Neck */}
          <rect x="54" y="86" width="12" height="10" fill="#edc39a" />

          {/* Hair tuft (brown, visible through helmet glass) */}
          <path
            d="M 38 42 Q 44 26 52 30 Q 60 22 68 30 Q 76 26 82 42 Q 84 50 60 50 Q 36 50 38 42 Z"
            fill="#6d4428"
          />
          {/* Hair highlight */}
          <path
            d="M 48 34 Q 54 28 60 30 Q 58 35 52 37 Z"
            fill="#8b5e3c" opacity="0.8"
          />

          {/* Face — warm skin tone */}
          <circle cx="60" cy="62" r="24" fill="#f5d0a9" />
          {/* Soft right-side shading for depth */}
          <path
            d="M 60 38 Q 82 44 84 62 Q 82 84 60 86 Z"
            fill="#d4a87c" opacity="0.28"
          />

          {/* Eyebrows (above the existing eye coords) */}
          <path d="M 37 48 Q 44 45 50 48" stroke="#5b3821" strokeWidth="2.5"
            fill="none" strokeLinecap="round" />
          <path d="M 70 48 Q 76 45 83 48" stroke="#5b3821" strokeWidth="2.5"
            fill="none" strokeLinecap="round" />

          {/* Nose — tiny */}
          <path d="M 60 60 Q 58 68 60 70 Q 62 68 60 60"
            stroke="#c9a07a" strokeWidth="1.2" fill="none" strokeLinecap="round" />

          {/* Face — stateful eyes + mouth */}
          {renderEyes()}
          {renderMouth()}

          {/* Helmet dome (glass — drawn LAST so it overlays face with tint) */}
          <circle
            cx="60" cy="56" r="44"
            fill={`url(#${uid}-helmet)`}
            stroke={visual.highlight} strokeWidth="1.4"
          />
          {/* Helmet sheen / reflection highlights */}
          <ellipse cx="38" cy="38" rx="6" ry="12" fill="#fff" opacity="0.55"
            transform="rotate(-22 38 38)" />
          <circle cx="44" cy="28" r="2.5" fill="#fff" opacity="0.8" />
          {/* Helmet bottom ring where dome meets collar */}
          <path d="M 22 94 Q 60 108 98 94" stroke="#cbd5e1" strokeWidth="3"
            fill="none" strokeLinecap="round" />

          {/* Ground shadow */}
          <ellipse cx="60" cy="122" rx="30" ry="3.5" fill="#000" opacity="0.2" />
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
          <div style={{ fontSize: 10, opacity: 0.7, fontWeight: 400, marginTop: 4 }}>
            Click to chat with AEGIS →
          </div>
        </div>
      )}
    </div>
    </>
  );
}
