import { useState } from 'react';
import { Modal, Input, Typography, Space, Alert } from 'antd';
import { WarningOutlined } from '@ant-design/icons';

interface KillConfirmModalProps {
  open: boolean;
  agentName: string;
  onConfirm: () => void;
  onCancel: () => void;
  loading?: boolean;
}

export default function KillConfirmModal({ open, agentName, onConfirm, onCancel, loading }: KillConfirmModalProps) {
  const [input, setInput] = useState('');

  const handleCancel = () => {
    setInput('');
    onCancel();
  };

  const handleOk = () => {
    if (input === 'KILL') {
      setInput('');
      onConfirm();
    }
  };

  return (
    <Modal
      title={<Space><WarningOutlined style={{ color: '#dc2626' }} /> Kill Agent</Space>}
      open={open}
      onOk={handleOk}
      onCancel={handleCancel}
      okText="Kill Agent"
      okButtonProps={{ danger: true, disabled: input !== 'KILL', loading }}
      cancelText="Cancel"
    >
      <Space direction="vertical" style={{ width: '100%' }} size="middle">
        <Alert
          type="error"
          message={`You are about to KILL agent "${agentName}"`}
          description="This sends SIGKILL to the agent process. The agent will remain killed until manually restarted. Heartbeat will stop within ~10 seconds."
          showIcon
        />
        <div>
          <Typography.Text strong>Type KILL to confirm:</Typography.Text>
          <Input
            value={input}
            onChange={(e) => setInput(e.target.value.toUpperCase())}
            placeholder="Type KILL"
            status={input.length > 0 && input !== 'KILL' ? 'error' : undefined}
            style={{ marginTop: 8 }}
            onPressEnter={handleOk}
          />
        </div>
      </Space>
    </Modal>
  );
}
