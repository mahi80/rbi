import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';

/**
 * Live pipeline progress for a single agent (keyed by agent_id in the Map).
 * Populated from `pipeline_progress` events on the /ws channel.
 */
export type PipelineProgress = {
  stage: string;
  progress: number;
  agentName?: string;
  updatedAt: number;
};

type WSEvent = {
  type:
    | 'heartbeat'
    | 'approval_created'
    | 'approval_resolved'
    | 'approval_updated'
    | 'agent_registered'
    | 'agent_alert'
    | 'pipeline_progress'
    | 'sandbox_run_started'
    | 'sandbox_probe_completed'
    | 'sandbox_run_completed'
    | 'pong';
  data: Record<string, unknown>;
  timestamp: number;
};

/**
 * Subscribe to the dashboard WebSocket at /ws and push live updates into
 * react-query + local state.
 *
 * - heartbeat / agent_registered / agent_alert -> invalidate the ['agents']
 *   query so polling-based pages pick up the change immediately.
 * - approval_created / approval_resolved -> invalidate ['approvals'].
 * - pipeline_progress -> buffer into local state, keyed by agent_id, so
 *   callers can render stage/progress bars on Governance Map nodes.
 *
 * Handles reconnect with exponential backoff capped at 30 s.
 */
export function useAgentWebSocket() {
  const qc = useQueryClient();
  const [connected, setConnected] = useState(false);
  const [pipelineProgress, setPipelineProgress] = useState<
    Map<string, PipelineProgress>
  >(new Map());
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimer = useRef<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    let backoffMs = 500;

    const buildWsUrl = (): string => {
      const base =
        (import.meta.env.VITE_API_BASE_URL as string | undefined) ||
        window.location.origin;
      return base.replace(/^http/, 'ws') + '/ws';
    };

    const connect = () => {
      if (cancelled) return;
      let ws: WebSocket;
      try {
        ws = new WebSocket(buildWsUrl());
      } catch {
        // URL was unreachable — schedule retry
        scheduleReconnect();
        return;
      }
      wsRef.current = ws;

      ws.onopen = () => {
        if (cancelled) {
          ws.close();
          return;
        }
        backoffMs = 500;
        setConnected(true);
      };

      ws.onmessage = (ev) => {
        let msg: WSEvent;
        try {
          msg = JSON.parse(ev.data);
        } catch {
          return;
        }
        switch (msg.type) {
          case 'heartbeat':
          case 'agent_registered':
          case 'agent_alert':
            qc.invalidateQueries({ queryKey: ['agents'] });
            break;
          case 'approval_created':
          case 'approval_resolved':
            qc.invalidateQueries({ queryKey: ['approvals'] });
            break;
          case 'pipeline_progress': {
            const d = msg.data as {
              agent_id?: string;
              stage?: string;
              progress?: number;
              agent_name?: string;
            };
            if (!d.agent_id || d.stage === undefined) break;
            setPipelineProgress((prev) => {
              const next = new Map(prev);
              next.set(d.agent_id as string, {
                stage: d.stage as string,
                progress: typeof d.progress === 'number' ? d.progress : 0,
                agentName: d.agent_name,
                updatedAt: msg.timestamp,
              });
              return next;
            });
            break;
          }
          case 'sandbox_run_started':
          case 'sandbox_probe_completed':
          case 'sandbox_run_completed': {
            const d = msg.data as { agent_id?: string; run_id?: string };
            if (d.agent_id) {
              qc.invalidateQueries({ queryKey: ['sandbox-runs', d.agent_id] });
            }
            if (d.run_id) {
              qc.invalidateQueries({ queryKey: ['sandbox-run', d.run_id] });
            }
            break;
          }
          case 'pong':
          default:
            break;
        }
      };

      ws.onclose = () => {
        setConnected(false);
        scheduleReconnect();
      };

      ws.onerror = () => {
        // onclose will fire next and schedule the retry
        try {
          ws.close();
        } catch {
          // ignore
        }
      };
    };

    const scheduleReconnect = () => {
      if (cancelled) return;
      if (reconnectTimer.current !== null) return;
      const delay = backoffMs;
      // Cap reconnect at 15s (was 30s) so a flaky WS recovers faster during
      // live demos. Backoff doubles as before: 0.5s, 1s, 2s, 4s, 8s, 15s max.
      backoffMs = Math.min(backoffMs * 2, 15000);
      reconnectTimer.current = window.setTimeout(() => {
        reconnectTimer.current = null;
        connect();
      }, delay);
    };

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer.current !== null) {
        window.clearTimeout(reconnectTimer.current);
        reconnectTimer.current = null;
      }
      if (wsRef.current) {
        // Prevent the onclose handler from scheduling another reconnect.
        wsRef.current.onclose = null;
        try {
          wsRef.current.close();
        } catch {
          // ignore
        }
        wsRef.current = null;
      }
    };
  }, [qc]);

  return { connected, pipelineProgress };
}
