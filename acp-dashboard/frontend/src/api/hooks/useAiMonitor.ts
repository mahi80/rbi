import { useCallback, useEffect, useRef, useState } from 'react';
import api from '../client';
import type { AiAlert, WSEvent } from '../types';

interface UseAiMonitorResult {
  alert: AiAlert | null;
  loading: boolean;
  error: string | null;
  clear: () => void;
}

/**
 * Takes the most recent "alert-worthy" WS event and calls POST /ai/monitor
 * to get a human-readable bubble payload. Debounces rapid bursts so we
 * don't fire the SLM on every heartbeat.
 */
const ALERT_EVENT_TYPES = new Set(['control_fired', 'agent_alert', 'approval_created']);

export function useAiMonitor(events: WSEvent[]): UseAiMonitorResult {
  const [alert, setAlert] = useState<AiAlert | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const lastProcessedTs = useRef<number>(0);

  useEffect(() => {
    // Pick the most recent alert-worthy event we haven't seen yet
    const latest = [...events].reverse().find(
      (e) => ALERT_EVENT_TYPES.has(e.type as string) && (e.timestamp || 0) > lastProcessedTs.current,
    );
    if (!latest) return;
    lastProcessedTs.current = latest.timestamp || 0;

    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .post<AiAlert>('/ai/monitor', {
        event_type: latest.type,
        event_data: latest.data,
        recent_events: events.slice(-5),
      })
      .then((res) => {
        if (!cancelled) {
          setAlert(res.data);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err?.message || 'ai_monitor failed');
          setLoading(false);
        }
      });

    return () => { cancelled = true; };
  }, [events]);

  const clear = useCallback(() => {
    setAlert(null);
    setError(null);
  }, []);

  return { alert, loading, error, clear };
}
