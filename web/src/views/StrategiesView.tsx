import { useState } from 'react';
import type { ConfigEntry } from '../types/api';
import { SchemaField } from '../components/controls/SchemaField';
import { mockConfigAuditTrail } from '../mocks/audit';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';

interface StrategiesViewProps {
  configList?: ConfigEntry[];
  onUpdateConfig?: (config: ConfigEntry[]) => void;
  canMutate?: () => boolean;
  isReadOnly?: boolean;
}

const GROUPS = [
  { id: 'all', label: 'All Settings' },
  { id: 'risk', label: 'Risk Parameters' },
  { id: 'strategy', label: 'Strategy Knobs' },
  { id: 'universe', label: 'Universe & Sectors' },
  { id: 'execution', label: 'Execution & Orders' },
  { id: 'audit', label: 'Audit History' },
] as const;

type GroupId = (typeof GROUPS)[number]['id'];

export function StrategiesView({ configList = [], onUpdateConfig, canMutate, isReadOnly = false }: StrategiesViewProps) {
  const items = configList;
  const [activeGroup, setActiveGroup] = useState<GroupId>('all');
  const [search, setSearch] = useState<string>('');
  const [toast, setToast] = useState<string | null>(null);

  const handleSave = (key: string, newValue: number | string | boolean, reason: string) => {
    if (canMutate && !canMutate()) return;
    const updated = items.map((item) =>
      item.key === key
        ? {
            ...item,
            value: newValue,
            version: item.version + 1,
          }
        : item
    );
    onUpdateConfig?.(updated);

    const changedItem = items.find((i) => i.key === key);
    const isSensitive = changedItem?.level === 'sensitive';

    if (isSensitive) {
      setToast(`Dispatched Telegram Confirmation code for ${key} (v${(changedItem?.version ?? 0) + 1}). Pending approval.`);
    } else {
      setToast(`Successfully updated ${key} to ${String(newValue)} (v${(changedItem?.version ?? 0) + 1}). Reason: ${reason}`);
    }

    setTimeout(() => setToast(null), 5000);
  };

  const filteredItems = items.filter((item) => {
    const matchesGroup = activeGroup === 'all' || item.group === activeGroup;
    const q = search.toLowerCase();
    const matchesSearch =
      item.key.toLowerCase().includes(q) ||
      (item.label && item.label.toLowerCase().includes(q)) ||
      item.description.toLowerCase().includes(q);
    return matchesGroup && matchesSearch;
  });

  const auditColumns: Column<(typeof mockConfigAuditTrail)[0]>[] = [
    {
      key: 'id',
      header: 'Audit ID',
      width: '90px',
      render: (a) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>{a.id}</span>,
    },
    {
      key: 'key',
      header: 'Config Key',
      render: (a) => <strong className="tnum">{a.key}</strong>,
    },
    {
      key: 'old_value',
      header: 'Old Val',
      align: 'right',
      render: (a) => <span className="tnum" style={{ color: 'var(--loss)' }}>{a.old_value}</span>,
    },
    {
      key: 'new_value',
      header: 'New Val',
      align: 'right',
      render: (a) => <span className="tnum" style={{ color: 'var(--gain)' }}>{a.new_value}</span>,
    },
    {
      key: 'updated_by',
      header: 'User',
      render: (a) => <Badge variant="neutral">{a.updated_by}</Badge>,
    },
    {
      key: 'telegram',
      header: 'Telegram 2FA',
      align: 'center',
      render: (a) => (
        <Badge variant={a.confirmed_via_telegram ? 'approved' : 'neutral'}>
          {a.confirmed_via_telegram ? 'CONFIRMED' : 'NORMAL'}
        </Badge>
      ),
    },
    {
      key: 'reason',
      header: 'Reason',
      render: (a) => <span style={{ color: 'var(--text-secondary)' }}>{a.reason}</span>,
    },
    {
      key: 'updated_at',
      header: 'Timestamp (IST)',
      align: 'right',
      render: (a) => (
        <span className="tnum" style={{ color: 'var(--text-muted)' }}>
          {new Date(a.updated_at).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })}
        </span>
      ),
    },
  ];

  return (
    <div className="v-strategies-view">
      {/* Toast Notification */}
      {toast && (
        <div
          style={{
            backgroundColor: 'var(--accent-subtle)',
            border: '1px solid var(--accent-border)',
            color: 'var(--accent)',
            padding: 'var(--space-2) var(--space-4)',
            borderRadius: 'var(--radius-sm)',
            fontSize: '12px',
            marginBottom: 'var(--space-3)',
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          <span>ℹ️</span>
          <span>{toast}</span>
        </div>
      )}

      {/* Group Tabs & Filter Bar */}
      <div className="panel" style={{ marginBottom: 'var(--space-3)' }}>
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            padding: 'var(--space-2) var(--space-3)',
            gap: 'var(--space-4)',
            flexWrap: 'wrap',
          }}
        >
          {/* Category Tabs */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap', maxWidth: '100%' }}>
            {GROUPS.map((g) => (
              <button
                key={g.id}
                type="button"
                className={`v-chart-btn ${activeGroup === g.id ? 'is-active' : ''}`}
                onClick={() => setActiveGroup(g.id)}
              >
                {g.label}
              </button>
            ))}
          </div>

          {/* Search Box */}
          {activeGroup !== 'audit' && (
            <input
              type="text"
              placeholder="Search registry parameters..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{
                backgroundColor: 'var(--bg-app)',
                border: '1px solid var(--border-subtle)',
                color: 'var(--text-primary)',
                padding: '4px 8px',
                fontSize: '11px',
                borderRadius: 'var(--radius-xs)',
                fontFamily: 'var(--font-mono)',
                flex: '1 1 200px',
                minWidth: 0,
                maxWidth: '100%',
              }}
            />
          )}
        </div>
      </div>

      {/* Main View Area */}
      {activeGroup === 'audit' ? (
        <div className="panel">
          <div className="panel-header">
            <span className="panel-title">Configuration Audit Trail</span>
            <span className="tnum" style={{ color: 'var(--text-secondary)' }}>VERSIONED POSTGRES AUDIT TRAIL</span>
          </div>
          <div className="panel-body" style={{ padding: 0 }}>
            <DenseTable
              columns={auditColumns}
              data={mockConfigAuditTrail}
              rowKey={(a) => a.id}
            />
          </div>
        </div>
      ) : (
        <div>
          {filteredItems.length > 0 ? (
            filteredItems.map((item) => (
              <SchemaField
                key={`${item.key}-${item.version}`}
                entry={item}
                onSave={handleSave}
                disabled={isReadOnly}
              />
            ))
          ) : (
            <div className="panel">
              <div className="panel-body" style={{ textAlign: 'center', color: 'var(--text-muted)', padding: '32px' }}>
                No configuration keys match your current filter.
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

