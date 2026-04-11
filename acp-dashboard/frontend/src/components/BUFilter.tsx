import { Segmented } from 'antd';

interface BUFilterProps {
  bus: string[];
  value: string;
  onChange: (bu: string) => void;
}

export default function BUFilter({ bus, value, onChange }: BUFilterProps) {
  const options = [
    { label: 'All', value: 'all' },
    ...bus.map((bu) => ({
      label: bu.charAt(0).toUpperCase() + bu.slice(1),
      value: bu,
    })),
  ];

  return (
    <Segmented
      options={options}
      value={value}
      onChange={(v) => onChange(v as string)}
      style={{ marginBottom: 16 }}
    />
  );
}
