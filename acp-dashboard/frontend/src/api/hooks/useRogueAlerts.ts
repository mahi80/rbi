import { useCallback, useEffect, useRef, useState } from 'react';
import api from '../client';
import type { AiQuickAction, MascotAlert, RogueAlertsResponse, RogueScannerStatus } from '../types';

interface UseRogueAlertsOptions {
  enabled?: boolean;
  pollMs?: number;
  unacknowledgedOnly?: boolean;
}

interface UseRogueAlertsResult {
  alerts: MascotAlert[];
  scanner: RogueScannerStatus | null;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<void>;
  ack: (id: string, eventType?: 'dismiss' | 'ack') => Promise<void>;
  markAllSeen: () => Promise<void>;
  runAction: (action: AiQuickAction, alertId?: string) => Promise<{ ok: boolean; message?: string }>;
  recordFeedback: (alertId: string, eventType: string) => Promise<void>;
}

/**
 * Polls /ai/rogue-alerts on an interval. Default cadence matches the
 * server-side scan tick so the Watch tab shows alerts within one round-trip
 * of detection. Pauses polling while the panel is closed (caller passes
 * `enabled={open}`).
 */
export function useRogueAlerts(opts: UseRogueAlertsOptions = {}): UseRogueAlertsResult {
  const { enabled = true, pollMs = 30000, unacknowledgedOnly = true } = opts;
  const [alerts, setAlerts] = useState<MascotAlert[]>([]);
  const [scanner, setScanner] = useState<RogueScannerStatus | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cancelled = useRef(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await api.get<RogueAlertsResponse>('/ai/rogue-alerts', {
        params: { unacknowledged_only: unacknowledgedOnly, limit: 50 },
      });
      if (cancelled.current) return;
      setAlerts(res.data.alerts || []);
      setScanner(res.data.scanner || null);
    } catch (err: any) {
      if (cancelled.current) return;
      setError(err?.message || 'rogue-alerts fetch failed');
    } finally {
      if (!cancelled.current) setLoading(false);
    }
  }, [unacknowledgedOnly]);

  useEffect(() => {
    cancelled.current = false;
    if (!enabled) return;
    refresh();
    const id = setInterval(refresh, pollMs);
    return () => {
      cancelled.current = true;
      clearInterval(id);
    };
  }, [enabled, pollMs, refresh]);

  const recordFeedback = useCallback(async (alertId: string, eventType: string) => {
    try {
      await api.post(`/ai/rogue-alerts/${alertId}/feedback`, { event_type: eventType });
    } catch {
      // Best-effort — never block the UI for a reward-signal log.
    }
  }, []);

  const ack = useCallback(async (id: string, eventType: 'dismiss' | 'ack' = 'dismiss') => {
    // v56.0 — log the feedback FIRST so the row carries the operator's
    // intent (dismiss vs ack vs an action that auto-acked). Best-effort.
    await recordFeedback(id, eventType);
    try {
      await api.post(`/ai/rogue-alerts/${id}/ack`);
      setAlerts((prev) => prev.filter((a) => a.id !== id));
    } catch (err: any) {
      setError(err?.message || 'ack failed');
    }
  }, [recordFeedback]);

  const markAllSeen = useCallback(async () => {
    try {
      await api.post('/ai/rogue-alerts/mark-seen');
      setAlerts((prev) => prev.map((a) => ({ ...a, seen: true })));
    } catch {
      /* swallow — badge clear is best-effort */
    }
  }, []);

  const runAction = useCallback(
    async (action: AiQuickAction, alertId?: string): Promise<{ ok: boolean; message?: string }> => {
      if (action.action && action.agent_id) {
        const verb = action.action.replace(/_agent$/, '');
        // v56.0 — log the operator's intent BEFORE firing the action,
        // so the reward-signal upstream captures intent regardless of
        // whether the action endpoint succeeds. Best-effort.
        if (alertId && (verb === 'pause' || verb === 'kill')) {
          await recordFeedback(alertId, verb);
        }
        try {
          await api.post(`/api/agents/${action.agent_id}/${verb}`);
          return { ok: true };
        } catch (err: any) {
          return { ok: false, message: err?.message || `${verb} failed` };
        }
      }
      if (action.action === 'post_report' && action.endpoint) {
        try {
          await api.post(action.endpoint, action.body ?? {});
          return { ok: true };
        } catch (err: any) {
          return { ok: false, message: err?.message || 'request failed' };
        }
      }
      return { ok: false, message: 'unhandled action' };
    },
    [recordFeedback],
  );

  return { alerts, scanner, loading, error, refresh, ack, markAllSeen, runAction, recordFeedback };
}
