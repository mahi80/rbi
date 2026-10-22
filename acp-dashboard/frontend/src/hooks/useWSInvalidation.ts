import { useEffect, useRef } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useWebSocketStore } from '../store/useWebSocket';

const EVENT_QUERY_MAP: Record<string, string[][]> = {
  heartbeat:           [['agents'], ['cost-summary'], ['controls'], ['drift'], ['sessions']],
  approval_created:    [['approvals']],
  approval_resolved:   [['approvals']],
  approval_updated:    [['approvals']],
  agent_registered:    [['agents']],
  agent_alert:         [['agents'], ['cost-summary']],
  cyber_risk_changed:        [['cyber-risk'], ['agents']],
  threat_detection:          [['cyber-risk', 'detections']],
  threat_detection_updated:  [['cyber-risk', 'detections']],
};

export function useWSInvalidation() {
  const queryClient = useQueryClient();
  const events = useWebSocketStore((s) => s.events);
  const lastProcessed = useRef(0);

  useEffect(() => {
    if (events.length === 0) return;
    if (events.length <= lastProcessed.current) return;

    const newEvents = events.slice(lastProcessed.current);
    lastProcessed.current = events.length;

    const keysToInvalidate = new Set<string>();
    for (const event of newEvents) {
      if (event.type === 'pong') continue;
      const queryKeys = EVENT_QUERY_MAP[event.type];
      if (queryKeys) {
        for (const key of queryKeys) {
          keysToInvalidate.add(JSON.stringify(key));
        }
      }
    }

    for (const keyStr of keysToInvalidate) {
      const key = JSON.parse(keyStr) as string[];
      queryClient.invalidateQueries({ queryKey: key });
    }
  }, [events, queryClient]);
}
