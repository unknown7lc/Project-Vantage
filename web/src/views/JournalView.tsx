import { Badge } from '../components/common/Badge';

interface DecisionEntry {
  id: string;
  symbol: string;
  action: 'BUY' | 'SELL';
  status: 'APPROVED' | 'REJECTED';
  strategy: string;
  timestamp: string;
  reasons: string[];
  riskCheckResult: string;
  approvedSizePaise: number;
}

const JOURNAL_ENTRIES: DecisionEntry[] = [
  {
    id: 'dec_01J9X8',
    symbol: 'RELIANCE',
    action: 'BUY',
    status: 'APPROVED',
    strategy: 'trend_breakout',
    timestamp: '2026-11-06T10:20:00+05:30',
    reasons: [
      'Closed above 20-day high on 1.9x 20-day average volume confirmation.',
      'News sentiment: Refinery margin upgrade report scored +0.62 (materiality: HIGH).',
      'Sector exposure post-trade: Energy 17.20% (well within 30% sector cap).',
    ],
    riskCheckResult: 'Passed all 11 Risk Gates. Issued HMAC-signed RiskApproval #ra_9921.',
    approvedSizePaise: 12257280, // ~₹1.22L
  },
  {
    id: 'dec_01J9X2',
    symbol: 'INFY',
    action: 'BUY',
    status: 'APPROVED',
    strategy: 'mean_reversion',
    timestamp: '2026-11-06T11:05:00+05:30',
    reasons: [
      'RSI-14 dipped to 28.4 (oversold) with lower Bollinger Band touch.',
      'Positive divergence on 5-minute bar close with ADX < 20.',
      'Earnings blackout check: Clear (Next results in 48 days).',
    ],
    riskCheckResult: 'Passed all 11 Risk Gates. Issued HMAC-signed RiskApproval #ra_9925.',
    approvedSizePaise: 13803750, // ~₹1.38L
  },
  {
    id: 'dec_01J9W5',
    symbol: 'TATASTEEL',
    action: 'BUY',
    status: 'REJECTED',
    strategy: 'trend_breakout',
    timestamp: '2026-11-06T11:45:00+05:30',
    reasons: [
      'Breakout candle observed on 5m chart with elevated volume.',
      'Candidate submitted to M8 Risk Engine for approval assessment.',
    ],
    riskCheckResult: 'REJECTED by Risk Gate RC-04: Metal sector exposure already at 29.4% (order would exceed 30% cap).',
    approvedSizePaise: 0,
  },
];

export function JournalView() {
  return (
    <div className="v-journal-view">
      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">M4 Decision Journal — "Why Did It Trade?"</span>
          <span className="tnum" style={{ color: 'var(--text-secondary)' }}>IMMUTABLE POSTGRES AUDIT LOG</span>
        </div>
        <div className="panel-body">
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
            {JOURNAL_ENTRIES.map((entry) => (
              <div
                key={entry.id}
                style={{
                  backgroundColor: 'var(--bg-app)',
                  border: '1px solid var(--border-subtle)',
                  borderRadius: 'var(--radius-sm)',
                  padding: 'var(--space-3) var(--space-4)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '8px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-2)' }}>
                    <span className="tnum" style={{ color: 'var(--text-muted)', fontSize: '11px' }}>{entry.id}</span>
                    <strong style={{ fontSize: '14px' }}>{entry.symbol}</strong>
                    <Badge variant={entry.action === 'BUY' ? 'buy' : 'sell'}>{entry.action}</Badge>
                    <Badge variant={entry.status === 'APPROVED' ? 'approved' : 'rejected'}>{entry.status}</Badge>
                    <Badge variant="strategy">{entry.strategy}</Badge>
                  </div>
                  <span className="tnum" style={{ color: 'var(--text-secondary)', fontSize: '11px' }}>
                    {new Date(entry.timestamp).toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false })} IST
                  </span>
                </div>

                <div style={{ fontSize: '12px', color: 'var(--text-secondary)', marginBottom: '8px', lineHeight: 1.6 }}>
                  <strong>Signal &amp; Evidence Basis:</strong>
                  <ul style={{ paddingLeft: '18px', marginTop: '4px' }}>
                    {entry.reasons.map((r, i) => (
                      <li key={i}>{r}</li>
                    ))}
                  </ul>
                </div>

                <div
                  style={{
                    backgroundColor: entry.status === 'APPROVED' ? 'var(--gain-subtle)' : 'var(--loss-subtle)',
                    border: `1px solid ${entry.status === 'APPROVED' ? 'var(--gain-border)' : 'var(--loss-border)'}`,
                    borderRadius: 'var(--radius-xs)',
                    padding: '6px 10px',
                    fontSize: '11px',
                    color: entry.status === 'APPROVED' ? 'var(--gain)' : 'var(--loss)',
                    fontFamily: 'var(--font-mono)',
                  }}
                >
                  <strong>Risk Engine Assessment:</strong> {entry.riskCheckResult}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

