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
import { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { useWebSocketStore } from '../store/useWebSocket';
import { useAiMonitor } from '../api/hooks/useAiMonitor';
import MascotSpeechBubble from './MascotSpeechBubble';
import MascotChatPanel from './MascotChatPanel';
import { useQPageOpener } from '../hooks/useQPageOpener';
import { useGuideStore, type GuidePanelTab } from '../store/useGuideStore';
import type { AiQuickAction } from '../api/types';

// User-provided static avatar asset. Lives at public/mascot/aegis.png,
// served as /mascot/aegis.png by vite + the FastAPI static mount.
const AVATAR_SRC = '/mascot/aegis.png';

const MASCOT_WIDTH = 110;
const MASCOT_HEIGHT = 110;
// v2: bumped so stale saved positions that overlapped content (e.g. the agent
// monitor's Agent Identity card) are discarded and the mascot resets to its safe
// bottom-right default. Users can still drag it anywhere; that re-persists here.
const POS_STORAGE_KEY = 'aegis_mascot_pos_v2';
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

interface StateVisual {
  color: string;       // state tint for the avatar ring + halo
  highlight: string;   // bright glow colour (outer halo, box shadow)
  tooltip: string;
}

// Traffic-light palette: green / amber / red. Conveyed via the halo + ring
// around the DiceBear avatar (avatar itself is stable across states).
const STATE_VISUALS: Record<MascotState, StateVisual> = {
  idle:        { color: '#16a34a', highlight: '#86efac', tooltip: 'All systems healthy' },
  active:      { color: '#16a34a', highlight: '#4ade80', tooltip: 'Agents running — all healthy' },
  alert:       { color: '#f59e0b', highlight: '#fcd34d', tooltip: 'Needs attention' },
  critical:    { color: '#dc2626', highlight: '#fca5a5', tooltip: 'Something is off' },
  celebrating: { color: '#a855f7', highlight: '#d8b4fe', tooltip: 'Approval granted!' },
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

  // Watch for ?q=help on the URL — fired when the user clicks a chapter
  // CTA inside ChapterPanel. The hook dispatches a q:auto-open event with
  // a tab field after a short delay; the listener below opens the panel
  // and switches to the requested tab (default 'chat') so the user lands
  // exactly where they expect.
  useQPageOpener();
  useEffect(() => {
    const onAutoOpen = (e: Event) => {
      const detail = (e as CustomEvent).detail as { tab?: string } | undefined;
      const tab = detail?.tab;
      if (tab === 'chat' || tab === 'guide' || tab === 'watch') {
        useGuideStore.getState().setActiveTab(tab as GuidePanelTab);
      }
      setChatOpen(true);
    };
    window.addEventListener('q:auto-open', onAutoOpen);
    return () => window.removeEventListener('q:auto-open', onAutoOpen);
  }, []);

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

      {/* Mascot avatar — DiceBear Notionists, hand-drawn illustration.
          State is conveyed by the surrounding halo + pulse ring + badges,
          not by re-rendering a new avatar per state. */}
      <div style={{
        width: 110, height: 110,
        position: 'relative',
        animation,
        transition: 'transform 0.2s',
        transform: hovered ? 'scale(1.1)' : undefined,
      }}>
        <img
          src={AVATAR_SRC}
          alt="Q"
          draggable={false}
          style={{
            width: '100%', height: '100%',
            objectFit: 'cover',
            borderRadius: '50%',
            background: '#fff',
            boxShadow: `0 0 0 3px ${visual.highlight}, 0 4px 14px rgba(0,0,0,0.18)`,
            transition: 'box-shadow 0.3s',
            pointerEvents: 'none',
          }}
        />

        {/* Subtle state-tinted overlay ring — provides colour feedback on top of the avatar */}
        <div style={{
          position: 'absolute',
          inset: 0,
          borderRadius: '50%',
          border: `2px solid ${visual.color}`,
          opacity: 0.25,
          pointerEvents: 'none',
        }} />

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
            Click to summon Q →
          </div>
        </div>
      )}
    </div>
    </>
  );
}
