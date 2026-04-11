import { useEffect } from 'react';
import { Typography, Card, Tabs, Form, Input, InputNumber, Switch, Button, message, Spin } from 'antd';
import {
  SlackOutlined,
  WindowsOutlined,
  SendOutlined,
  MailOutlined,
  ClockCircleOutlined,
} from '@ant-design/icons';
import { useNotificationConfig, useSaveNotificationConfig } from '../api/hooks/useNotifications';

export default function Notifications() {
  const [form] = Form.useForm();
  const { data, isLoading } = useNotificationConfig();
  const saveConfig = useSaveNotificationConfig();

  useEffect(() => {
    if (data?.config) {
      form.setFieldsValue(data.config);
    }
  }, [data, form]);

  if (isLoading) return <Spin size="large" style={{ display: 'block', margin: '80px auto' }} />;

  const handleSave = async () => {
    const values = await form.validateFields();
    saveConfig.mutate(values, {
      onSuccess: () => message.success('Configuration saved'),
      onError: () => message.error('Failed to save'),
    });
  };

  const items = [
    {
      key: 'slack',
      label: <span><SlackOutlined /> Slack</span>,
      children: (
        <Form.Item name="slack_webhook_url" label="Webhook URL">
          <Input placeholder="https://hooks.slack.com/services/..." />
        </Form.Item>
      ),
    },
    {
      key: 'teams',
      label: <span><WindowsOutlined /> Teams</span>,
      children: (
        <Form.Item name="teams_webhook_url" label="Webhook URL">
          <Input placeholder="https://outlook.office.com/webhook/..." />
        </Form.Item>
      ),
    },
    {
      key: 'telegram',
      label: <span><SendOutlined /> Telegram</span>,
      children: (
        <>
          <Form.Item name="telegram_bot_token" label="Bot Token">
            <Input placeholder="123456:ABC-DEF..." />
          </Form.Item>
          <Form.Item name="telegram_chat_id" label="Chat ID">
            <Input placeholder="-1001234567890" />
          </Form.Item>
        </>
      ),
    },
    {
      key: 'email',
      label: <span><MailOutlined /> Email / SMTP</span>,
      children: (
        <>
          <Form.Item name="smtp_host" label="SMTP Host"><Input placeholder="smtp.gmail.com" /></Form.Item>
          <Form.Item name="smtp_port" label="SMTP Port"><InputNumber min={1} max={65535} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="smtp_user" label="SMTP User"><Input placeholder="user@example.com" /></Form.Item>
          <Form.Item name="smtp_pass" label="SMTP Password"><Input.Password placeholder="App password..." /></Form.Item>
          <Form.Item name="admin_email" label="Admin Email"><Input placeholder="admin@company.com" /></Form.Item>
          <Form.Item name="admin_phone" label="Admin Phone"><Input placeholder="+91..." /></Form.Item>
          <Form.Item name="cc_emails" label="CC Emails"><Input placeholder="email1@co.com, email2@co.com" /></Form.Item>
        </>
      ),
    },
    {
      key: 'routing',
      label: <span><ClockCircleOutlined /> Routing & Hours</span>,
      children: (
        <>
          <Form.Item name="business_hours_start" label="Business Hours Start (0-23)"><InputNumber min={0} max={23} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="business_hours_end" label="Business Hours End (0-23)"><InputNumber min={0} max={23} style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="business_hours_only" label="Business Hours Only" valuePropName="checked"><Switch /></Form.Item>
          <Form.Item name="flag_off_hours" label="Flag Off-Hours Activity" valuePropName="checked"><Switch /></Form.Item>
          <Form.Item name="critical_channels" label="Critical Alert Channels"><Input placeholder="slack, email" /></Form.Item>
          <Form.Item name="warning_channels" label="Warning Alert Channels"><Input placeholder="slack" /></Form.Item>
        </>
      ),
    },
  ];

  return (
    <>
      <Typography.Title level={3}>Notification Settings</Typography.Title>

      <Card>
        <Form form={form} layout="vertical">
          <Tabs items={items} />
          <div style={{ textAlign: 'right', marginTop: 16 }}>
            <Button type="primary" onClick={handleSave} loading={saveConfig.isPending} size="large">
              Save Configuration
            </Button>
          </div>
        </Form>
      </Card>
    </>
  );
}
