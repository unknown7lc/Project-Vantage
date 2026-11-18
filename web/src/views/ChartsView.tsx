import { useMemo, useState } from 'react';
import { CandleChart } from '../components/charts/CandleChart';
import { mockChartData, resampleCandles, type ChartTimeframe } from '../mocks/candles';
import { Badge } from '../components/common/Badge';
import { isMockApiMode } from '../utils/operatorAuth';
import './ChartsView.css';

const SYMBOLS = ['RELIANCE', 'INFY', 'HDFCBANK', 'TCS'] as const;
type SymbolKey = (typeof SYMBOLS)[number];

const TIMEFRAMES: readonly ChartTimeframe[] = ['1m', '5m', '15m', '1D'];
type TimeframeKey = ChartTimeframe;

export function ChartsView() {
  const [selectedSymbol, setSelectedSymbol] = useState<SymbolKey>('RELIANCE');
  const [selectedTf, setSelectedTf] = useState<TimeframeKey>('5m');
  const [showVolume, setShowVolume] = useState<boolean>(true);
  const [showMarkers, setShowMarkers] = useState<boolean>(true);

  const isMock = isMockApiMode();
  const data = mockChartData[selectedSymbol] || mockChartData.RELIANCE;
  const displayCandles = useMemo(
    () => resampleCandles(data.candles, selectedTf),
    [data.candles, selectedTf]
  );

  if (!isMock) {
    return (
      <div className="panel">
        <div className="panel-header">
          <span className="panel-title">Intraday Market Charts</span>
        </div>
        <div className="panel-body" style={{ padding: '32px', textAlign: 'center', color: 'var(--text-muted)', fontSize: '12px' }}>
          Live intraday candle endpoint (<code>/api/v1/charts/candles</code>) is not yet available from the backend. Market data continues to be evaluated inside the bot tick engine.
        </div>
      </div>
    );
  }

  return (
    <div className="v-charts-view">
      {/* Control Strip */}
      <div className="panel" style={{ marginBottom: 'var(--space-3)' }}>
        <div className="v-charts-header">
          {/* Symbol Selectors */}
          <div className="v-charts-symbols">
            {SYMBOLS.map((sym) => (
              <button
                key={sym}
                type="button"
                className={`v-chart-btn ${selectedSymbol === sym ? 'is-active' : ''}`}
                onClick={() => setSelectedSymbol(sym)}
              >
                {sym}
              </button>
            ))}
          </div>

          {/* Timeframe Selectors */}
          <div className="v-charts-tfs">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                type="button"
                className={`v-chart-btn v-chart-btn--tf ${selectedTf === tf ? 'is-active' : ''}`}
                onClick={() => setSelectedTf(tf)}
              >
                {tf}
              </button>
            ))}
          </div>

          {/* Instrument Stats Strip */}
          <div className="v-charts-stats">
            <div>
              <span className="v-stat-sub">LTP:</span>
              <strong className="tnum" style={{ color: 'var(--text-primary)' }}>₹{data.ltp}</strong>
            </div>
            <div>
              <span className="v-stat-sub">HIGH:</span>
              <span className="tnum" style={{ color: 'var(--gain)' }}>₹{data.dayHigh}</span>
            </div>
            <div>
              <span className="v-stat-sub">LOW:</span>
              <span className="tnum" style={{ color: 'var(--loss)' }}>₹{data.dayLow}</span>
            </div>
            <div>
              <span className="v-stat-sub">VOL:</span>
              <span className="tnum">{data.dayVolume}</span>
            </div>
          </div>

          {/* View Toggles */}
          <div className="v-charts-toggles">
            <label className="v-checkbox-label">
              <input
                type="checkbox"
                checked={showVolume}
                onChange={(e) => setShowVolume(e.target.checked)}
              />
              <span>Volume</span>
            </label>
            <label className="v-checkbox-label">
              <input
                type="checkbox"
                checked={showMarkers}
                onChange={(e) => setShowMarkers(e.target.checked)}
              />
              <span>Trade Overlay</span>
            </label>
          </div>
        </div>
      </div>

      {/* TradingView Lightweight Chart */}
      <CandleChart
        candles={displayCandles}
        markers={showMarkers && selectedTf !== '1D' ? data.markers : []}
        priceLines={showMarkers ? data.priceLines : []}
        showVolume={showVolume}
        height={480}
      />

      {/* Technical Features & Indicators Bar */}
      <div className="panel" style={{ marginTop: 'var(--space-3)' }}>
        <div className="panel-header">
          <span className="panel-title">Live Technical Indicators &amp; Signals</span>
          <span className="tnum" style={{ color: 'var(--text-secondary)' }}>VIEWING {selectedTf.toUpperCase()} BARS</span>
        </div>
        <div className="panel-body">
          <div className="v-indicator-grid">
            <div className="v-indicator-item">
              <span className="v-indicator-label">EMA Stack</span>
              <span className="tnum" style={{ color: 'var(--gain)' }}>EMA-20 &gt; EMA-50 (Bullish)</span>
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">RSI (14)</span>
              <span className="tnum">58.4 (Neutral Momentum)</span>
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">ADX Trend Strength</span>
              <span className="tnum">27.8 (Trending Regime)</span>
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">ATR (14)</span>
              <span className="tnum">₹28.40 (Stop Mult: 1.5x)</span>
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">VWAP Benchmark</span>
              <span className="tnum">₹{data.ltp} (Above VWAP)</span>
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">Strategy Signal</span>
              <Badge variant="strategy">trend_breakout</Badge>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

