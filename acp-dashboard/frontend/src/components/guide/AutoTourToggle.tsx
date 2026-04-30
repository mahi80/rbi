/**
 * AutoTourToggle — small floating button top-right of the 3D stage.
 * When ON, the Guide auto-cycles through the 12 chapters every 8s.
 */
import { useEffect } from 'react';
import { Button, Tooltip } from 'antd';
import {
  PlayCircleOutlined,
  PauseCircleOutlined,
} from '@ant-design/icons';

interface Props {
  enabled: boolean;
  onToggle: (next: boolean) => void;
  onTick: () => void;
  intervalMs?: number;
}

export default function AutoTourToggle({
  enabled,
  onToggle,
  onTick,
  intervalMs = 8000,
}: Props) {
  useEffect(() => {
    if (!enabled) return;
    const t = setInterval(onTick, intervalMs);
    return () => clearInterval(t);
  }, [enabled, intervalMs, onTick]);

  return (
    <Tooltip
      title={
        enabled
          ? `Auto-tour ON — advancing every ${intervalMs / 1000}s. Click to pause.`
          : 'Auto-tour cycles through all 12 chapters automatically. Great for demos.'
      }
      placement="left"
    >
      <Button
        type={enabled ? 'primary' : 'default'}
        ghost={!enabled}
        icon={enabled ? <PauseCircleOutlined /> : <PlayCircleOutlined />}
        onClick={() => onToggle(!enabled)}
        style={{
          position: 'absolute',
          top: 16,
          right: 16,
          zIndex: 20,
          background: enabled ? '#6366f1' : 'rgba(20, 21, 28, 0.7)',
          borderColor: enabled ? '#6366f1' : 'rgba(99, 102, 241, 0.4)',
          color: '#ffffff',
        }}
      >
        {enabled ? 'Auto-tour' : 'Auto-tour'}
      </Button>
    </Tooltip>
  );
}
