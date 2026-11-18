import { useState } from 'react';
import type { DecisionJournalEntry, DecisionAction, RiskGateResult } from '../types/api';
import { isMockApiMode } from '../utils/operatorAuth';
import { mockDecisionJournal } from '../mocks/fixtures';
import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';
import { Icon } from '../components/common/Icon';
import './JournalView.css';

interface JournalViewProps {
  decisions?: DecisionJournalEntry[];
  onUpdateDecisions?: (decisions: DecisionJournalEntry[]) => void;
}

type ActionFilter = 'ALL' | DecisionAction;
type GateFilter = 'ALL' | RiskGateResult;

export function JournalView({ decisions }: JournalViewProps) {
  const entries = decisions ?? (isMockApiMode() ? mockDecisionJournal : []);
  const [actionFilter, setActionFilter] = useState<ActionFilter>('ALL');
  const [gateFilter, setGateFilter] = useState<GateFilter>('ALL');
  const [search, setSearch] = useState<string>('');
  const [activeEntry, setActiveEntry] = useState<DecisionJournalEntry | null>(null);
  const [copied, setCopied] = useState<boolean>(false);

  // KPIs
  const totalDecisions = entries.length;
  const entriesCount = entries.filter((e) => e.action === 'ENTER_LONG').length;
  const skippedCount = entries.filter((e) => e.action === 'SKIP_ENTRY').length;
  const exitsCount = entries.filter((e) => e.action === 'EXIT_SQUAREOFF').length;

  const handleCopyRationale = () => {
    if (!activeEntry) return;
    navigator.clipboard.writeText(activeEntry.llm_reasoning);
    setCopied(true);
    setTimeout(() => setCopied(false), 3000);
  };

  // Filtering
  const q = search.toLowerCase();
  const filteredEntries = entries.filter((entry) => {
    const matchAction = actionFilter === 'ALL' || entry.action === actionFilter;
    const matchGate = gateFilter === 'ALL' || entry.risk_gate_result === gateFilter;
    const matchQuery =
      entry.symbol.toLowerCase().includes(q) ||
      entry.strategy.toLowerCase().includes(q) ||
      entry.id.toLowerCase().includes(q) ||
      entry.llm_reasoning.toLowerCase().includes(q);

    return matchAction && matchGate && matchQuery;
  });

  const columns: Column<DecisionJournalEntry>[] = [
    {
      key: 'id',
      header: 'Audit ID',
      width: '95px',
      render: (r) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>{r.id}</span>,
    },
    {
      key: 'timestamp',
      header: 'Time (IST)',
      width: '90px',
      render: (r) => (
        <span className="tnum" style={{ color: 'var(--text-secondary)' }}>
          {new Date(r.timestamp).toLocaleTimeString('en-IN', {
            timeZone: 'Asia/Kolkata',
            hour12: false,
          })}
        </span>
      ),
    },
    {
      key: 'symbol',
      header: 'Symbol',
      width: '110px',
      render: (r) => (
        <div style={{ display: 'flex', alignItems: 'center', gap: '4px' }}>
          <strong className="tnum">{r.symbol}</strong>
          <span style={{ fontSize: '9px', color: 'var(--text-muted)', border: '1px solid var(--border-subtle)', padding: '1px 3px' }}>
            NSE
          </span>
        </div>
      ),
    },
    {
      key: 'strategy',
      header: 'Strategy',
      render: (r) => <Badge variant="strategy">{r.strategy}</Badge>,
    },
    {
      key: 'action',
      header: 'Bot Action',
      align: 'center',
      render: (r) => {
        let badgeClass = 'enter';
        if (r.action === 'EXIT_SQUAREOFF') badgeClass = 'exit';
        else if (r.action === 'SKIP_ENTRY') badgeClass = 'skip';
        return <span className={`v-action-badge ${badgeClass}`}>{r.action}</span>;
      },
    },
    {
      key: 'confidence_score',
      header: 'Confidence',
      align: 'right',
      render: (r) => (
        <span
          className="tnum"
          style={{
            fontWeight: 700,
            color: r.confidence_score >= 0.75 ? 'var(--gain)' : r.confidence_score >= 0.50 ? 'var(--warning)' : 'var(--loss)',
          }}
        >
          {(r.confidence_score * 100).toFixed(0)}%
        </span>
      ),
    },
    {
      key: 'risk_gate_result',
      header: 'Risk Gate',
      align: 'center',
      render: (r) => (
        <Badge variant={r.risk_gate_result === 'PASSED' ? 'approved' : 'rejected'}>
          {r.risk_gate_result}
        </Badge>
      ),
    },
    {
      key: 'rationale_preview',
      header: 'Chain-of-Thought Rationale Summary',
      render: (r) => {
        const firstLine = r.llm_reasoning.split('\n').filter(Boolean)[0] || '';
        return (
          <span
            style={{
              color: 'var(--text-secondary)',
              fontSize: '11px',
              fontFamily: 'var(--font-mono)',
              display: 'inline-block',
              maxWidth: '380px',
              overflow: 'hidden',
              textOverflow: 'ellipsis',
              whiteSpace: 'nowrap',
            }}
          >
            {firstLine}
          </span>
        );
      },
    },
    {
      key: 'inspect',
      header: 'Audit Trace',
      align: 'center',
      render: (r) => (
        <button
          type="button"
          className="v-btn-inspect-rationale"
          onClick={() => setActiveEntry(r)}
        >
          INSPECT RATIONALE →
        </button>
      ),
    },
  ];

  return (
    <div className="v-journal-view">
      {/* 1. Decision Journal KPI Summary */}
      <div className="v-journal-kpi-grid">
        <div className="v-journal-kpi-card">
          <span className="v-journal-kpi-label">Decisions Logged</span>
          <div className="v-journal-kpi-val tnum">{totalDecisions}</div>
          <span className="v-journal-kpi-sub tnum">Immutable Postgres Log</span>
        </div>

        <div className="v-journal-kpi-card">
          <span className="v-journal-kpi-label">Entries Approved</span>
          <div className="v-journal-kpi-val tnum" style={{ color: 'var(--gain)' }}>
            {entriesCount}
          </div>
          <span className="v-journal-kpi-sub tnum">Risk Gates Passed</span>
        </div>

        <div className="v-journal-kpi-card">
          <span className="v-journal-kpi-label">Entries Skipped / Blocked</span>
          <div className="v-journal-kpi-val tnum" style={{ color: 'var(--loss)' }}>
            {skippedCount}
          </div>
          <span className="v-journal-kpi-sub tnum">Risk Gates / Low Conviction</span>
        </div>

        <div className="v-journal-kpi-card">
          <span className="v-journal-kpi-label">Square-Offs Triggered</span>
          <div className="v-journal-kpi-val tnum" style={{ color: 'var(--warning)' }}>
            {exitsCount}
          </div>
          <span className="v-journal-kpi-sub tnum">Target / Exhaustion Hits</span>
        </div>
      </div>

      {/* 2. Filter Toolbar */}
      <div className="v-journal-toolbar">
        <div className="v-journal-filters-left">
          <span className="v-journal-filter-label">Action:</span>
          {(['ALL', 'ENTER_LONG', 'EXIT_SQUAREOFF', 'SKIP_ENTRY'] as ActionFilter[]).map((act) => (
            <button
              key={act}
              type="button"
              className={`v-journal-filter-btn ${actionFilter === act ? 'is-active' : ''}`}
              onClick={() => setActionFilter(act)}
            >
              {act}
            </button>
          ))}

          <span className="v-journal-filter-label" style={{ marginLeft: '8px' }}>Risk Gate:</span>
          {(['ALL', 'PASSED', 'BLOCKED'] as GateFilter[]).map((gate) => (
            <button
              key={gate}
              type="button"
              className={`v-journal-filter-btn ${gateFilter === gate ? 'is-active' : ''}`}
              onClick={() => setGateFilter(gate)}
            >
              {gate}
            </button>
          ))}
        </div>

        <input
          type="text"
          placeholder="Search symbol, strategy, rationale..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="v-journal-search-input"
        />
      </div>

      {/* 3. Decision Journal Table */}
      <div className="panel">
        <div className="panel-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span className="panel-title">Autonomous Decision Journal &amp; Reasoning — "Why Did It Trade?"</span>
          <span className="tnum" style={{ color: 'var(--text-secondary)' }}>
            SHOWING {filteredEntries.length} OF {entries.length} AUDIT RECORDS
          </span>
        </div>

        <div className="panel-body" style={{ padding: 0 }}>
          <DenseTable
            columns={columns}
            data={filteredEntries}
            rowKey={(r) => r.id}
            emptyMessage="No autonomous trade decisions match your filter criteria."
          />
        </div>
      </div>

      {/* 4. Interactive LLM Explanation Modal */}
      {activeEntry && (
        <div className="v-modal-overlay" onClick={() => setActiveEntry(null)}>
          <div className="v-modal-container" onClick={(e) => e.stopPropagation()}>
            <div className="v-modal-header">
              <div className="v-modal-title-group">
                <span className="v-modal-title">LLM Decision Rationale &amp; Chain-of-Thought Audit</span>
                <span className="tnum" style={{ color: 'var(--text-muted)', fontSize: '11px' }}>
                  [{activeEntry.id}]
                </span>
              </div>
              <button
                type="button"
                className="v-modal-close-btn"
                onClick={() => setActiveEntry(null)}
              >
                ✕
              </button>
            </div>

            <div className="v-modal-body">
              {/* Metadata Grid */}
              <div className="v-modal-meta-grid">
                <div className="v-modal-meta-item">
                  <span className="v-modal-meta-label">Instrument</span>
                  <span className="v-modal-meta-val tnum">{activeEntry.symbol} (NSE)</span>
                </div>
                <div className="v-modal-meta-item">
                  <span className="v-modal-meta-label">Strategy Engine</span>
                  <span className="v-modal-meta-val">{activeEntry.strategy}</span>
                </div>
                <div className="v-modal-meta-item">
                  <span className="v-modal-meta-label">Action &amp; Gate</span>
                  <div style={{ display: 'flex', gap: '4px', alignItems: 'center' }}>
                    <span className="v-modal-meta-val">{activeEntry.action}</span>
                    <Badge variant={activeEntry.risk_gate_result === 'PASSED' ? 'approved' : 'rejected'}>
                      {activeEntry.risk_gate_result}
                    </Badge>
                  </div>
                </div>
                <div className="v-modal-meta-item">
                  <span className="v-modal-meta-label">Composite Conviction</span>
                  <span
                    className="v-modal-meta-val tnum"
                    style={{
                      color: activeEntry.confidence_score >= 0.75 ? 'var(--gain)' : 'var(--warning)',
                    }}
                  >
                    {(activeEntry.confidence_score * 100).toFixed(0)}%
                  </span>
                </div>
              </div>

              {/* Rationale Code Block */}
              <div>
                <span className="v-news-stat-label" style={{ display: 'block', marginBottom: '6px' }}>
                  Multi-Factor Evaluator Chain-of-Thought Rationale
                </span>
                <pre className="v-rationale-box">{activeEntry.llm_reasoning}</pre>
              </div>
            </div>

            <div className="v-modal-footer">
              <span className="tnum" style={{ fontSize: '11px', color: 'var(--text-muted)' }}>
                Recorded: {new Date(activeEntry.timestamp).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} IST
              </span>
              <div style={{ display: 'flex', gap: '8px' }}>
                <button
                  type="button"
                  className="v-btn-inspect-rationale flex items-center gap-1.5"
                  onClick={handleCopyRationale}
                >
                  {copied ? (
                    <>
                      <Icon name="check" size={12} />
                      <span>COPIED TO CLIPBOARD</span>
                    </>
                  ) : (
                    <span>COPY RATIONALE</span>
                  )}
                </button>
                <button
                  type="button"
                  className="v-news-chip-btn"
                  onClick={() => setActiveEntry(null)}
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
