/**
 * ChapterQCard — Q narrator card embedded in ChapterPanel.
 *
 * Renders Q's chapter-specific opener, 3 starter prompts, and a free-form
 * "Type your own…" input. Clicking a prompt POSTs to /ai/ask via the
 * existing useAiAsk hook (same backend as the floating mascot) and inline-
 * renders the answer right inside the card.
 *
 * No modal, no popover, no separate panel — Q is just there, in context.
 */
import { useEffect, useRef, useState } from 'react';
import { Avatar, Button, Input, Spin, Tooltip } from 'antd';
import { SendOutlined, RobotOutlined, MessageOutlined } from '@ant-design/icons';
import { useAiAsk } from '../../api/hooks/useAiAsk';
import type { ChapterQPrompts } from '../../data/chapter_q_prompts';

interface Props {
  chapterId: string;
  prompts: ChapterQPrompts;
}

const AVATAR_SRC = '/mascot/aegis.png';

export default function ChapterQCard({ chapterId, prompts }: Props) {
  const { turns, sending, send, reset } = useAiAsk();
  const [input, setInput] = useState('');

  // When chapter changes, clear the conversation so the user starts fresh
  // with the new chapter's opener.
  // (useAiAsk holds turns in local state, so calling reset() is enough.)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  // We intentionally re-bind only on chapterId changes.
  useChapterReset(chapterId, reset);

  const onSendCustom = async () => {
    const t = input.trim();
    if (!t) return;
    setInput('');
    await send(t);
  };

  return (
    <div
      style={{
        background: 'rgba(99, 102, 241, 0.06)',
        border: '1px solid rgba(99, 102, 241, 0.25)',
        borderRadius: 8,
        padding: 14,
        marginTop: 12,
      }}
    >
      <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
        <Avatar
          src={AVATAR_SRC}
          icon={<RobotOutlined />}
          size={36}
          style={{ flexShrink: 0, background: '#1a1d2e' }}
        />
        <div style={{ flex: 1, minWidth: 0 }}>
          <div
            style={{
              fontSize: 12,
              color: '#9096ab',
              fontWeight: 600,
              letterSpacing: 0.5,
              marginBottom: 4,
            }}
          >
            Q SAYS
          </div>
          <div style={{ color: '#e2e5ed', fontSize: 13, lineHeight: 1.55 }}>
            {prompts.opener}
          </div>
        </div>
      </div>

      {/* Starter prompts */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          gap: 6,
          marginTop: 12,
          marginBottom: 10,
        }}
      >
        {prompts.prompts.map((p) => (
          <Tooltip key={p} title="Ask Q">
            <Button
              size="small"
              type="default"
              icon={<MessageOutlined />}
              onClick={() => send(p)}
              disabled={sending}
              style={{
                background: 'rgba(99, 102, 241, 0.1)',
                borderColor: 'rgba(99, 102, 241, 0.3)',
                color: '#c7d2fe',
                fontSize: 12,
              }}
            >
              {p}
            </Button>
          </Tooltip>
        ))}
      </div>

      {/* Inline answer area */}
      {turns.length > 0 && (
        <div
          style={{
            background: 'rgba(10, 11, 16, 0.5)',
            border: '1px solid rgba(99, 102, 241, 0.15)',
            borderRadius: 6,
            padding: 10,
            maxHeight: 220,
            overflowY: 'auto',
            marginBottom: 10,
            fontSize: 12,
            lineHeight: 1.55,
          }}
        >
          {turns.map((t) => (
            <div
              key={t.id}
              style={{
                marginBottom: 8,
                color: t.role === 'user' ? '#a5b4fc' : '#e2e5ed',
              }}
            >
              <strong style={{ marginRight: 6, opacity: 0.7 }}>
                {t.role === 'user' ? 'You' : 'Q'}:
              </strong>
              {t.loading ? <Spin size="small" /> : <span>{t.text}</span>}
              {t.error && (
                <div style={{ color: '#fca5a5', fontSize: 11, marginTop: 2 }}>
                  {t.error}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Free-form input */}
      <Input.Group compact style={{ display: 'flex' }}>
        <Input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onPressEnter={onSendCustom}
          placeholder="Ask Q anything about this chapter…"
          disabled={sending}
          style={{
            flex: 1,
            background: 'rgba(10, 11, 16, 0.4)',
            borderColor: 'rgba(99, 102, 241, 0.25)',
            color: '#e2e5ed',
          }}
        />
        <Button
          type="primary"
          icon={<SendOutlined />}
          onClick={onSendCustom}
          disabled={sending || !input.trim()}
        />
      </Input.Group>
    </div>
  );
}

/* --- helpers --- */

function useChapterReset(chapterId: string, reset: () => void) {
  const prev = useRef(chapterId);
  useEffect(() => {
    if (prev.current !== chapterId) {
      reset();
      prev.current = chapterId;
    }
  }, [chapterId, reset]);
}
