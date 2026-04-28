/**
 * LicenseGate — v60.0 full-screen blocking modal for invalid/expiring licenses.
 *
 * Polls /api/license/gate-state every 10 s. Renders nothing when the
 * gate is in `allow` or `warn` state. Renders a full-screen overlay
 * modal when in `block`, `kill_grace`, or `kill` — the modal cannot be
 * dismissed by the operator until the backend reports the gate has
 * cleared (renewal landed + tick re-evaluated within 60 s).
 *
 * Mounted once in App.tsx so it covers every route. The modal is the
 * "Q acts" half of the license enforcement gate — the alerts surfaced
 * by ai_rogue_detector tell the operator there's a problem, this
 * modal forces them to address it before continuing.
 */
import { useEffect, useState } from 'react';

type GateState = 'allow' | 'warn' | 'block' | 'kill_grace' | 'kill';

interface GateInfo {
  state: GateState;
  reason: string;
  days_remaining: number;
  agents_used: number;
  agents_remaining: number;
  kill_grace_started_at: string | null;
  kill_grace_remaining_seconds: number;
  allows_onboarding: boolean;
  allows_heartbeat: boolean;
}

const POLL_INTERVAL_MS = 10_000;

const STATE_TINTS: Record<GateState, { bg: string; ring: string; title: string; emoji: string }> = {
  allow:      { bg: '#0f172a', ring: '#22c55e', title: 'Q is watching',           emoji: '✓' },
  warn:       { bg: '#0f172a', ring: '#eab308', title: 'License expires soon',     emoji: '⚠' },
  block:      { bg: '#0c0c0c', ring: '#dc2626', title: 'License gate engaged',     emoji: '🛑' },
  kill_grace: { bg: '#0c0c0c', ring: '#dc2626', title: 'License invalid — grace',  emoji: '⏳' },
  kill:       { bg: '#0c0c0c', ring: '#7f1d1d', title: 'License invalid — agents stopped', emoji: '⛔' },
};

function formatHoursMinutes(seconds: number): string {
  if (seconds <= 0) return '0m';
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h <= 0) return `${m}m`;
  return `${h}h ${m}m`;
}

export default function LicenseGate() {
  const [gate, setGate] = useState<GateInfo | null>(null);

  useEffect(() => {
    let cancelled = false;
    const poll = async () => {
      try {
        const r = await fetch('/api/license/gate-state');
        if (!r.ok) return;
        const j: GateInfo = await r.json();
        if (!cancelled) setGate(j);
      } catch {
        // network blip — keep prior state until next tick
      }
    };
    poll();
    const id = window.setInterval(poll, POLL_INTERVAL_MS);
    return () => { cancelled = true; window.clearInterval(id); };
  }, []);

  if (!gate) return null;
  // Allow + warn → no modal. Warn surfaces via the regular Watch tab + a
  // top banner elsewhere; only the hard-block states render the overlay.
  if (gate.state === 'allow' || gate.state === 'warn') return null;

  const tint = STATE_TINTS[gate.state];
  const isKillGrace = gate.state === 'kill_grace';
  const isKill = gate.state === 'kill';

  return (
    <div
      role="dialog"
      aria-modal="true"
      style={{
        position: 'fixed',
        inset: 0,
        zIndex: 99999,
        background: 'rgba(2, 6, 23, 0.92)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        padding: 24,
        backdropFilter: 'blur(4px)',
      }}
    >
      <div
        style={{
          maxWidth: 560,
          width: '100%',
          background: tint.bg,
          color: '#f1f5f9',
          border: `2px solid ${tint.ring}`,
          borderRadius: 16,
          padding: '32px 36px',
          boxShadow: `0 0 60px ${tint.ring}55, 0 8px 32px rgba(0,0,0,0.6)`,
          fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif',
        }}
      >
        <div style={{
          display: 'flex',
          alignItems: 'center',
          gap: 14,
          marginBottom: 18,
        }}>
          <div style={{
            fontSize: 36,
            lineHeight: 1,
            filter: 'drop-shadow(0 0 8px rgba(255,255,255,0.2))',
          }}>{tint.emoji}</div>
          <div>
            <div style={{
              fontSize: 11,
              fontWeight: 700,
              letterSpacing: 2,
              color: tint.ring,
              textTransform: 'uppercase',
            }}>
              ACP License Enforcement Gate
            </div>
            <div style={{ fontSize: 24, fontWeight: 700, marginTop: 4 }}>
              {tint.title}
            </div>
          </div>
        </div>

        <div style={{
          fontSize: 14,
          lineHeight: 1.55,
          color: '#cbd5e1',
          marginBottom: 22,
        }}>
          {gate.reason || 'License gate is currently restricting platform actions.'}
        </div>

        <div style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 12,
          marginBottom: 24,
          fontSize: 12,
        }}>
          <Stat label="Days remaining"      value={String(gate.days_remaining)} />
          <Stat label="Agents used"          value={`${gate.agents_used}${gate.agents_remaining >= 0 ? ` / ${gate.agents_used + gate.agents_remaining}` : ''}`} />
          {isKillGrace && (
            <>
              <Stat
                label="Grace remaining"
                value={formatHoursMinutes(gate.kill_grace_remaining_seconds)}
                accent={tint.ring}
              />
              <Stat
                label="Heartbeats blocked"
                value="Yes — 423 to all agents"
                accent={tint.ring}
              />
            </>
          )}
          {isKill && (
            <Stat
              label="Status"
              value="All agents stopped"
              accent={tint.ring}
            />
          )}
          <Stat label="New onboarding"  value={gate.allows_onboarding ? 'Allowed' : 'Refused'} />
          <Stat label="Existing agents"  value={gate.allows_heartbeat ? 'Running' : 'Stopped'} />
        </div>

        <div style={{
          display: 'flex',
          gap: 12,
          flexWrap: 'wrap',
          marginBottom: 16,
        }}>
          <a
            href="/license"
            style={{
              display: 'inline-block',
              padding: '12px 24px',
              background: tint.ring,
              color: '#0f172a',
              borderRadius: 8,
              textDecoration: 'none',
              fontWeight: 700,
              fontSize: 14,
            }}
          >
            Open license page →
          </a>
          <a
            href="mailto:sales@acpgovernance.com?subject=ACP%20License%20Renewal"
            style={{
              display: 'inline-block',
              padding: '12px 24px',
              background: 'transparent',
              color: '#cbd5e1',
              border: '1px solid #475569',
              borderRadius: 8,
              textDecoration: 'none',
              fontWeight: 600,
              fontSize: 14,
            }}
          >
            Contact sales
          </a>
        </div>

        <div style={{
          fontSize: 11,
          color: '#64748b',
          paddingTop: 14,
          borderTop: '1px solid #1e293b',
          lineHeight: 1.5,
        }}>
          The gate clears within 60 seconds of a successful license renewal.
          If you believe this is in error, ops can temporarily disable the gate
          via <code style={{ color: '#cbd5e1' }}>ACP_LICENSE_GATE_DISABLED=1</code>
          {' '}— but the alert continues to fire and an audit row records the override.
        </div>
      </div>
    </div>
  );
}

function Stat({ label, value, accent }: { label: string; value: string; accent?: string }) {
  return (
    <div style={{
      background: 'rgba(15, 23, 42, 0.8)',
      borderRadius: 8,
      padding: '10px 14px',
      border: '1px solid rgba(71, 85, 105, 0.5)',
    }}>
      <div style={{
        fontSize: 10,
        letterSpacing: 0.5,
        textTransform: 'uppercase',
        color: '#64748b',
        marginBottom: 4,
      }}>
        {label}
      </div>
      <div style={{
        fontSize: 14,
        fontWeight: 600,
        color: accent || '#f1f5f9',
      }}>
        {value}
      </div>
    </div>
  );
}
