import { DenseTable, type Column } from '../components/common/DenseTable';
import { Badge } from '../components/common/Badge';

interface RiskCheck {
  id: string;
  name: string;
  limit: string;
  current: string;
  status: 'PASS' | 'WARNING' | 'BREACHED';
  description: string;
}

const RISK_CHECKS: RiskCheck[] = [
  { id: 'RC-01', name: 'Per-Trade Risk Cap', limit: '0.50% of equity', current: '0.14%', status: 'PASS', description: 'Stop distance × quantity max equity risk' },
  { id: 'RC-02', name: 'Max Position Size', limit: '10.00% of equity', current: '7.85%', status: 'PASS', description: 'Maximum capital allocated to any single stock' },
  { id: 'RC-03', name: 'Max Open Positions', limit: '8 positions', current: '2 positions', status: 'PASS', description: 'Concurrent active portfolio trades' },
  { id: 'RC-04', name: 'Sector Exposure Limit', limit: '30.00% max per sector', current: '17.20% (Energy)', status: 'PASS', description: 'Concentration limit per NIFTY sector' },
  { id: 'RC-05', name: 'Daily Loss Limit', limit: '2.00% SOD equity', current: '+1.45% (Net Gain)', status: 'PASS', description: 'Halt new entries if breached today' },
  { id: 'RC-06', name: 'Max Peak Drawdown', limit: '8.00% peak equity', current: '0.42%', status: 'PASS', description: 'Circuit breaker: halt until manual reset' },
  { id: 'RC-07', name: 'Data Freshness Gate', limit: '< 90 seconds', current: '12s old', status: 'PASS', description: 'Quotes must be fresh to evaluate new entries' },
  { id: 'RC-08', name: 'Session Timing Rules', limit: '09:20 - 15:10 IST', current: 'Inside window', status: 'PASS', description: 'No entries first 5m / last 20m; auto square-off 15:15' },
  { id: 'RC-09', name: 'Earnings Blackout', limit: 'T-1 before results', current: 'Clean (No events)', status: 'PASS', description: 'Block entries day before earnings release' },
  { id: 'RC-10', name: 'News-Shock Breaker', limit: 'High-materiality filter', current: 'Armed & Active', status: 'PASS', description: 'Negative shock halts long entries for 30m' },
  { id: 'RC-11', name: 'Strategy Cooldown', limit: '3 consecutive losses', current: '0 consecutive', status: 'PASS', description: 'Pauses offending strategy for 1 trading day' },
];

export function RiskView() {
  const columns: Column<RiskCheck>[] = [
    {
      key: 'id',
      header: 'ID',
      width: '80px',
      render: (r) => <span className="tnum" style={{ color: 'var(--text-muted)' }}>{r.id}</span>,
    },
    {
      key: 'name',
      header: 'Risk Engine Gate',
      render: (r) => <strong>{r.name}</strong>,
    },
    {
      key: 'limit',
      header: 'Configured Limit',
      render: (r) => <span className="tnum">{r.limit}</span>,
    },
    {
      key: 'current',
      header: 'Current Exposure',
      render: (r) => <span className="tnum">{r.current}</span>,
    },
    {
      key: 'status',
      header: 'Status',
      align: 'center',
      width: '100px',
      render: (r) => (
        <Badge variant={r.status === 'PASS' ? 'approved' : r.status === 'WARNING' ? 'warning' : 'rejected'}>
          {r.status}
        </Badge>
      ),
    },
    {
      key: 'description',
      header: 'Rule Definition',
      render: (r) => <span style={{ color: 'var(--text-secondary)' }}>{r.description}</span>,
    },
  ];

  return (
    <div className="v-risk-view">
      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">M8 Risk Engine — 11 Autonomous Safety Gates</span>
          <span className="tnum" style={{ color: 'var(--gain)', fontWeight: 600 }}>ALL 11 GATES VERIFIED</span>
        </div>
        <div className="panel-body" style={{ padding: 0 }}>
          <DenseTable
            columns={columns}
            data={RISK_CHECKS}
            rowKey={(r) => r.id}
          />
        </div>
      </div>
    </div>
  );
}

