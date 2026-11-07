import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { api } from './api/client';
import { paiseToInr, formatPnl } from './utils/format';
import './App.css';

const queryClient = new QueryClient();

export function VantageShell() {
  const apiBase = import.meta.env.VITE_API_BASE || 'http://localhost:3000';

  const { data: health } = useQuery({
    queryKey: ['health'],
    queryFn: api.getHealth,
    refetchInterval: 5000,
  });

  const { data: portfolio } = useQuery({
    queryKey: ['portfolio'],
    queryFn: api.getPortfolioSummary,
    refetchInterval: 5000,
  });

  const { data: positions } = useQuery({
    queryKey: ['positions'],
    queryFn: api.getPositions,
    refetchInterval: 5000,
  });

  const dayPnl = portfolio
    ? formatPnl(portfolio.day_pnl_paise, portfolio.day_pnl_pct)
    : null;

  return (
    <div className="app-container">
      {/* Dense Institutional Header */}
      <header className="top-header">
        <div className="brand-section">
          <span className="brand-title">Project Vantage</span>
          <span className="badge-mode">{health?.mode || 'PAPER'} MODE</span>
        </div>
        <div className="header-status-strip">
          <div>
            <span className="status-indicator"></span>
            <span>SYSTEM {health?.status?.toUpperCase() || 'READY'}</span>
          </div>
          <div className="timestamp">SESSION: {health?.session?.toUpperCase() || 'OPEN'}</div>
          <div className="tnum">IST: {new Date().toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata' })}</div>
        </div>
      </header>

      {/* Main Content */}
      <main className="main-content">
        {/* Metric Overview Strip */}
        <div className="metrics-grid">
          <div className="metric-card">
            <div className="metric-label">Total Equity</div>
            <div className="metric-value tnum">
              {portfolio ? paiseToInr(portfolio.total_equity_paise) : '—'}
            </div>
            <div className="metric-sub">
              Starting: {portfolio ? paiseToInr(portfolio.initial_capital_paise) : '—'}
            </div>
          </div>

          <div className="metric-card">
            <div className="metric-label">Day PnL</div>
            <div className={`metric-value tnum ${dayPnl?.className || ''}`}>
              {dayPnl ? `${dayPnl.arrow} ${dayPnl.text}` : '—'}
            </div>
            <div className="metric-sub">Realised + Unrealised</div>
          </div>

          <div className="metric-card">
            <div className="metric-label">Available Margin</div>
            <div className="metric-value tnum">
              {portfolio ? paiseToInr(portfolio.available_margin_paise) : '—'}
            </div>
            <div className="metric-sub">Cash Buffer</div>
          </div>

          <div className="metric-card">
            <div className="metric-label">Open Positions</div>
            <div className="metric-value tnum">
              {portfolio ? portfolio.open_positions_count : '—'}
            </div>
            <div className="metric-sub">Max allowed: 8</div>
          </div>
        </div>

        {/* Live Positions Table */}
        <div className="panel">
          <div className="panel-header">
            <span className="panel-title">Active Paper Positions (NIFTY 50)</span>
            <span className="tnum">{positions?.length || 0} Open</span>
          </div>
          <div className="panel-body" style={{ padding: 0 }}>
            <table className="dense-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Side</th>
                  <th className="text-right">Qty</th>
                  <th className="text-right">Entry (₹)</th>
                  <th className="text-right">LTP (₹)</th>
                  <th className="text-right">Unrealised PnL</th>
                  <th className="text-right">Stop Loss</th>
                  <th className="text-right">Target</th>
                  <th>Strategy</th>
                </tr>
              </thead>
              <tbody>
                {positions && positions.length > 0 ? (
                  positions.map((pos) => {
                    const pnl = formatPnl(pos.unrealized_pnl_paise, pos.unrealized_pnl_pct);
                    return (
                      <tr key={pos.id}>
                        <td><strong>{pos.symbol}</strong></td>
                        <td>
                          <span className={`badge-side ${pos.side.toLowerCase()}`}>
                            {pos.side}
                          </span>
                        </td>
                        <td className="text-right tnum">{pos.quantity}</td>
                        <td className="text-right tnum">{pos.entry_price}</td>
                        <td className="text-right tnum">{pos.current_price}</td>
                        <td className={`text-right tnum ${pnl.className}`}>
                          {pnl.arrow} {pnl.text}
                        </td>
                        <td className="text-right tnum">{pos.stop_loss}</td>
                        <td className="text-right tnum">{pos.target}</td>
                        <td><span className="badge-mode">{pos.strategy}</span></td>
                      </tr>
                    );
                  })
                ) : (
                  <tr>
                    <td colSpan={9} style={{ textAlign: 'center', padding: '24px', color: 'var(--text-muted)' }}>
                      No active positions. Monitoring NIFTY 50 universe...
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Contract & Environment Status Panel */}
        <div className="panel">
          <div className="panel-header">
            <span className="panel-title">Contract v0 &amp; Environment Handshake</span>
            <span className="tnum">OpenAPI 3.1.0</span>
          </div>
          <div className="panel-body">
            <div className="env-config-box">
              <div><strong>Contract File:</strong> <span className="tnum">/contract/openapi.yaml</span></div>
              <div><strong>Active Endpoint:</strong> <span className="tnum">{apiBase}</span> (Fallback to Mock Fixtures)</div>
              <div><strong>Conventions:</strong> Integer paise currency, decimal string prices, accessible sign+arrow PnL</div>
            </div>
          </div>
        </div>
      </main>

      {/* Terminal Footer */}
      <footer className="app-footer">
        <div>Project Vantage · Contract v0 Handshake</div>
        <div className="tnum">WP-03 · React 19 + TypeScript + TanStack Query</div>
      </footer>
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <VantageShell />
    </QueryClientProvider>
  );
}
