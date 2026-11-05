import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import './App.css';

const queryClient = new QueryClient();

export function VantageShell() {
  const apiBase = import.meta.env.VITE_API_BASE || 'http://localhost:3000';

  return (
    <div className="app-container">
      {/* Dense Trading Terminal Header */}
      <header className="top-header">
        <div className="brand-section">
          <span className="brand-title">Project Vantage</span>
          <span className="badge-mode">PAPER MODE</span>
        </div>
        <div className="header-status-strip">
          <div>
            <span className="status-indicator"></span>
            <span>SYSTEM READY</span>
          </div>
          <div className="timestamp">SESSION: PRE-OPEN</div>
          <div className="tnum">IST: {new Date().toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata' })}</div>
        </div>
      </header>

      {/* Main Content */}
      <main className="main-content">
        <div className="panel">
          <div className="panel-header">
            <span className="panel-title">WP-02 Web Console Verification</span>
            <span className="tnum">v0.1.0-alpha</span>
          </div>
          <div className="panel-body">
            <div className="metrics-grid">
              <div className="metric-card">
                <div className="metric-label">Target Universe</div>
                <div className="metric-value">NIFTY 50</div>
                <div className="metric-sub">50 Constituents</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Execution Mode</div>
                <div className="metric-value">Simulated</div>
                <div className="metric-sub">Paper Broker (Zero Risk)</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Virtual Capital</div>
                <div className="metric-value tnum">₹10,00,000</div>
                <div className="metric-sub">Editable in Config</div>
              </div>
              <div className="metric-card">
                <div className="metric-label">Tick Cadence</div>
                <div className="metric-value tnum">1 min</div>
                <div className="metric-sub">5-min bar evaluations</div>
              </div>
            </div>

            <div className="panel-title" style={{ marginBottom: '8px' }}>Environment Configuration</div>
            <div className="env-config-box">
              <div><strong>API Base Endpoint:</strong> <span className="tnum">{apiBase}</span></div>
              <div><strong>Design System:</strong> Plain CSS tokens (Hairline borders, Tabular numerals, Calm Dark UI)</div>
              <div><strong>Owner:</strong> Utkrist (Frontend, Dashboards &amp; Control Surface)</div>
            </div>
          </div>
        </div>
      </main>

      {/* Terminal Footer */}
      <footer className="app-footer">
        <div>Project Vantage · Clean-sheet NSE paper trading bot</div>
        <div className="tnum">Build: WP-02 Skeleton · React + TS + Vite</div>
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
