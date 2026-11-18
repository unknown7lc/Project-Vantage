import { useEffect, useState } from 'react';
import type { AuditLogEntry, ConfigEntry, ConfigUpdateResponse } from '../types/api';
import { api, ApiHttpError } from '../api/client';
import { isMockApiMode } from '../utils/operatorAuth';
import { SchemaField } from '../components/controls/SchemaField';
import { mockConfigAuditTrail } from '../mocks/audit';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';

interface StrategiesViewProps {
  configList?: ConfigEntry[];
  onSaveConfigKey?: (
    key: string,
    newValue: number | string | boolean,
    expectedVersion: number,
    reason: string
  ) => Promise<ConfigUpdateResponse>;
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

export function StrategiesView({
  configList = [],
  onSaveConfigKey,
  canMutate,
  isReadOnly = false,
}: StrategiesViewProps) {
  const isMock = isMockApiMode();
  const items = configList;
  const [activeGroup, setActiveGroup] = useState<GroupId>('all');
  const [search, setSearch] = useState<string>('');
  const [toast, setToast] = useState<{ message: string; tone: 'info' | 'danger' } | null>(null);
  const [liveAudit, setLiveAudit] = useState<AuditLogEntry[]>([]);
  const [auditError, setAuditError] = useState<string | null>(null);

  useEffect(() => {
    if (isMock || activeGroup !== 'audit' || isReadOnly) return;
    let cancelled = false;
    api
      .getAudit(100)
      .then((rows) => {
        if (!cancelled) {
          setAuditError(null);
          setLiveAudit(rows);
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const msg = err instanceof Error ? err.message : 'Failed to load audit log.';
        setAuditError(msg);
      });
    return () => {
      cancelled = true;
    };
  }, [isMock, activeGroup, isReadOnly]);

  const showNotice = (message: string, tone: 'info' | 'danger' = 'info') => {
    setToast({ message, tone });
    setTimeout(() => setToast(null), 6000);
  };

  const handleSave = async (key: string, newValue: number | string | boolean, reason: string) => {
    if (canMutate && !canMutate()) {
      throw new Error('Operator unlock required');
    }
    const targetItem = items.find((i) => i.key === key);
    if (!targetItem || !onSaveConfigKey) return;

    try {
      const res = await onSaveConfigKey(key, newValue, targetItem.version, reason);
      if (res.status === 'PENDING_CONFIRMATION') {
        const reqId = res.change_request_id ? ` [${res.change_request_id}]` : '';
        showNotice(
          `Telegram 2FA required for ${key}${reqId}. Approve via /confirm_${res.change_request_id ?? '<id>'} in Telegram (value remains ${String(res.entry.value)} until confirmed).`
        );
      } else {
        showNotice(
          `Updated ${key} to ${String(res.entry.value)} (v${res.entry.version}). Reason: ${reason}`
        );
      }
    } catch (err: unknown) {
      if (err instanceof ApiHttpError) {
        if (err.status === 409) {
          showNotice(`Version conflict on ${key}: someone else updated it. Reloaded latest values.`, 'danger');
        } else if (err.status === 422) {
          showNotice(`Validation failed for ${key}: ${err.detail || err.message}`, 'danger');
        } else {
          showNotice(err.detail || err.message, 'danger');
        }
      } else {
        showNotice(err instanceof Error ? err.message : `Failed to update ${key}.`, 'danger');
      }
      throw err;
    }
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

  const mockAuditColumns: Column<(typeof mockConfigAuditTrail)[0]>[] = [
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

  const liveAuditColumns: Column<AuditLogEntry>[] = [
    {
      key: 'id',
      header: 'ID',
      width: '70px',
      render: (a) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>#{a.id}</span>,
    },
    {
      key: 'action',
      header: 'Action',
      render: (a) => <Badge variant="neutral">{a.action}</Badge>,
    },
    {
      key: 'target',
      header: 'Target',
      render: (a) => <strong className="tnum">{a.target ?? '—'}</strong>,
    },
    {
      key: 'before',
      header: 'Before',
      align: 'right',
      render: (a) => <span className="tnum" style={{ color: 'var(--loss)' }}>{a.before !== null && a.before !== undefined ? JSON.stringify(a.before) : '—'}</span>,
    },
    {
      key: 'after',
      header: 'After',
      align: 'right',
      render: (a) => <span className="tnum" style={{ color: 'var(--gain)' }}>{a.after !== null && a.after !== undefined ? JSON.stringify(a.after) : '—'}</span>,
    },
    {
      key: 'actor',
      header: 'Actor',
      render: (a) => <Badge variant="neutral">{a.actor}</Badge>,
    },
    {
      key: 'detail',
      header: 'Detail',
      render: (a) => <span style={{ color: 'var(--text-secondary)' }}>{a.detail ?? '—'}</span>,
    },
    {
      key: 'ts',
      header: 'Timestamp (IST)',
      align: 'right',
      render: (a) => (
        <span className="tnum" style={{ color: 'var(--text-muted)' }}>
          {new Date(a.ts).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })}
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
            backgroundColor: toast.tone === 'danger' ? 'var(--loss-subtle)' : 'var(--accent-subtle)',
            border: `1px solid ${toast.tone === 'danger' ? 'var(--loss-border)' : 'var(--accent-border)'}`,
            color: toast.tone === 'danger' ? 'var(--loss)' : 'var(--accent)',
            padding: 'var(--space-2) var(--space-4)',
            borderRadius: 'var(--radius-sm)',
            fontSize: '12px',
            marginBottom: 'var(--space-3)',
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
          }}
        >
          <span>{toast.tone === 'danger' ? '⚠️' : 'ℹ️'}</span>
          <span>{toast.message}</span>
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
            {isMock ? (
              <DenseTable
                columns={mockAuditColumns}
                data={mockConfigAuditTrail}
                rowKey={(a) => a.id}
              />
            ) : isReadOnly ? (
              <div style={{ padding: '24px', textAlign: 'center', color: 'var(--text-muted)', fontSize: '12px' }}>
                Unlock Operator controls to view the live Postgres audit trail.
              </div>
            ) : auditError ? (
              <div style={{ padding: '24px', textAlign: 'center', color: 'var(--loss)', fontSize: '12px' }}>
                {auditError}
              </div>
            ) : (
              <DenseTable
                columns={liveAuditColumns}
                data={liveAudit}
                rowKey={(a) => String(a.id)}
                emptyMessage="No audit log entries recorded yet."
              />
            )}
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
