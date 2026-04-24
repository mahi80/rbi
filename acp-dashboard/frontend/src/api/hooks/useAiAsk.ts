import { useCallback, useState } from 'react';
import api from '../client';
import type { AiAskResponse } from '../types';

export interface ChatTurn {
  id: string;
  role: 'user' | 'aegis';
  text: string;
  response?: AiAskResponse;
  loading?: boolean;
  error?: string;
}

interface UseAiAskResult {
  turns: ChatTurn[];
  sending: boolean;
  send: (text: string) => Promise<void>;
  reset: () => void;
}

function makeId() {
  return Math.random().toString(36).slice(2, 10);
}

/** Tracks a single-user conversation with the AEGIS mascot. */
export function useAiAsk(): UseAiAskResult {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [sending, setSending] = useState(false);

  const send = useCallback(async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    const userTurn: ChatTurn = { id: makeId(), role: 'user', text: trimmed };
    const pendingTurn: ChatTurn = { id: makeId(), role: 'aegis', text: '', loading: true };
    setTurns((prev) => [...prev, userTurn, pendingTurn]);
    setSending(true);
    try {
      const res = await api.post<AiAskResponse>('/ai/ask', { text: trimmed });
      setTurns((prev) =>
        prev.map((t) =>
          t.id === pendingTurn.id
            ? { ...t, loading: false, text: res.data.answer, response: res.data }
            : t,
        ),
      );
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : 'Request failed';
      setTurns((prev) =>
        prev.map((t) =>
          t.id === pendingTurn.id ? { ...t, loading: false, error: message, text: 'Sorry, something went wrong.' } : t,
        ),
      );
    } finally {
      setSending(false);
    }
  }, []);

  const reset = useCallback(() => setTurns([]), []);

  return { turns, sending, send, reset };
}
