import { create } from 'zustand';
import type { WSEvent } from '../api/types';

interface WSState {
  connected: boolean;
  events: WSEvent[];
  lastHeartbeat: Record<string, number>;
  pendingApprovals: number;
  ws: WebSocket | null;
  connect: (url: string) => void;
  disconnect: () => void;
}

export const useWebSocketStore = create<WSState>((set, get) => ({
  connected: false,
  events: [],
  lastHeartbeat: {},
  pendingApprovals: 0,
  ws: null,

  connect: (url: string) => {
    const ws = new WebSocket(url);

    ws.onopen = () => {
      set({ connected: true, ws });
      // Send ping every 30s
      const pingInterval = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: 'ping' }));
        }
      }, 30000);
      ws.addEventListener('close', () => clearInterval(pingInterval));
    };

    ws.onmessage = (msg) => {
      try {
        const event: WSEvent = JSON.parse(msg.data);
        set((state) => ({
          events: [...state.events.slice(-100), event], // Keep last 100
          lastHeartbeat: event.type === 'heartbeat'
            ? { ...state.lastHeartbeat, [String(event.data.agent_id)]: Date.now() }
            : state.lastHeartbeat,
          pendingApprovals: event.type === 'approval_created'
            ? state.pendingApprovals + 1
            : event.type === 'approval_resolved'
              ? Math.max(0, state.pendingApprovals - 1)
              : state.pendingApprovals,
        }));
      } catch { /* ignore non-JSON messages */ }
    };

    ws.onclose = () => {
      set({ connected: false, ws: null });
      // Auto-reconnect after 3s
      setTimeout(() => {
        if (!get().connected) get().connect(url);
      }, 3000);
    };

    ws.onerror = () => ws.close();
  },

  disconnect: () => {
    get().ws?.close();
    set({ connected: false, ws: null });
  },
}));
