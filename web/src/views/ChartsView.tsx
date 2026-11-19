import { useMemo, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import { CandleChart } from '../components/charts/CandleChart';
import {
  mockChartData,
  type CandleItem,
  type ChartTimeframe,
  type PriceLineItem,
  type TradeMarkerItem,
} from '../mocks/candles';
import { mockUniverse } from '../mocks/fixtures';
import { Badge } from '../components/common/Badge';
import { isMockApiMode } from '../utils/operatorAuth';
import type { ClosedPosition, DecisionJournalEntry, Position } from '../types/api';
import './ChartsView.css';

const TIMEFRAMES: readonly ChartTimeframe[] = ['1m', '5m', '15m', '1D'];

interface ChartsViewProps {
  selectedSymbol?: string;
  onSelectSymbol?: (symbol: string) => void;
  positions?: Position[];
  tradeHistory?: ClosedPosition[];
  decisions?: DecisionJournalEntry[];
  pollingActive?: boolean;
}

function formatCompactVolume(vol: number): string {
  if (!Number.isFinite(vol) || vol <= 0) return '0';
  if (vol >= 1_000_000) return `${(vol / 1_000_000).toFixed(2)}M`;
  if (vol >= 1_000) return `${(vol / 1_000).toFixed(1)}K`;
  return String(Math.round(vol));
}

function snapMarkerTime(isoTimestamp: string, candles: CandleItem[]): number | null {
  if (candles.length === 0) return null;
  const targetSec = Math.floor(new Date(isoTimestamp).getTime() / 1000);
  if (!Number.isFinite(targetSec)) return null;
  const first = candles[0].time;
  const last = candles[candles.length - 1].time;
  if (targetSec < first - 1800 || targetSec > last + 1800) return null;

  let bestTime = candles[0].time;
  let bestDiff = Math.abs(candles[0].time - targetSec);
  for (const c of candles) {
    const diff = Math.abs(c.time - targetSec);
    if (diff < bestDiff) {
      bestDiff = diff;
      bestTime = c.time;
    }
  }
  return bestTime;
}

function formatSourceLabel(source?: string): string {
  if (!source) return '—';
  if (source === 'live_intraday+db') return 'LIVE + DB';
  if (source === 'live_intraday') return 'LIVE 1M';
  if (source === 'db_candles_5m') return 'DB 5M';
  if (source === 'mock') return 'MOCK';
  return source.toUpperCase();
}

export function ChartsView({
  selectedSymbol,
  onSelectSymbol,
  positions = [],
  tradeHistory = [],
  decisions = [],
  pollingActive = false,
}: ChartsViewProps) {
  const [localSymbol, setLocalSymbol] = useState<string>('RELIANCE');
  const [selectedTf, setSelectedTf] = useState<ChartTimeframe>('5m');
  const [showVolume, setShowVolume] = useState<boolean>(true);
  const [showMarkers, setShowMarkers] = useState<boolean>(true);

  const activeSymbol = selectedSymbol || localSymbol;
  const isMock = isMockApiMode();

  const handleSymbolChange = (sym: string) => {
    setLocalSymbol(sym);
    onSelectSymbol?.(sym);
  };

  const quickSymbols = useMemo(() => {
    const candidates = [
      activeSymbol,
      ...positions.map((p) => p.symbol),
      'RELIANCE',
      'INFY',
      'HDFCBANK',
      'TCS',
    ];
    return Array.from(new Set(candidates)).slice(0, 5);
  }, [activeSymbol, positions]);

  const { data: chartRes, isLoading, isFetching, isError } = useQuery({
    queryKey: ['chartCandles', activeSymbol, selectedTf],
    queryFn: () => api.getChartCandles(activeSymbol, selectedTf, 200),
    refetchInterval: pollingActive ? 60000 : false,
    staleTime: 30000,
  });

  const candles = useMemo<CandleItem[]>(() => {
    if (!chartRes?.candles) return [];
    return chartRes.candles
      .map((c) => ({
        time: c.time,
        open: parseFloat(c.open),
        high: parseFloat(c.high),
        low: parseFloat(c.low),
        close: parseFloat(c.close),
        volume: c.volume,
      }))
      .filter((c) => Number.isFinite(c.open) && Number.isFinite(c.close));
  }, [chartRes]);

  const { markers, priceLines } = useMemo(() => {
    const lines: PriceLineItem[] = [];
    const marks: TradeMarkerItem[] = [];

    const matchingPositions = positions.filter((p) => p.symbol === activeSymbol);
    for (const p of matchingPositions) {
      const target = parseFloat(p.target);
      const entry = parseFloat(p.entry_price);
      const stop = parseFloat(p.stop_loss);
      if (Number.isFinite(target) && target > 0) {
        lines.push({ price: target, color: '#2da44e', title: 'TARGET' });
      }
      if (Number.isFinite(entry) && entry > 0) {
        lines.push({ price: entry, color: '#d29922', title: 'ENTRY' });
      }
      if (Number.isFinite(stop) && stop > 0) {
        lines.push({ price: stop, color: '#cf222e', title: 'STOP LOSS' });
      }

      const mTime = snapMarkerTime(p.opened_at, candles);
      if (mTime !== null && selectedTf !== '1D') {
        marks.push({
          time: mTime,
          position: p.side === 'BUY' ? 'belowBar' : 'aboveBar',
          color: p.side === 'BUY' ? '#2da44e' : '#cf222e',
          shape: p.side === 'BUY' ? 'arrowUp' : 'arrowDown',
          text: `${p.side} @ ${p.entry_price}`,
        });
      }
    }

    const matchingTrades = tradeHistory.filter((t) => t.symbol === activeSymbol);
    for (const t of matchingTrades) {
      const entryTime = snapMarkerTime(t.opened_at, candles);
      if (entryTime !== null) {
        marks.push({
          time: entryTime,
          position: t.side === 'BUY' ? 'belowBar' : 'aboveBar',
          color: '#2da44e',
          shape: 'arrowUp',
          text: `${t.side} @ ${t.entry_price}`,
        });
      }
      const exitTime = snapMarkerTime(t.closed_at, candles);
      if (exitTime !== null) {
        marks.push({
          time: exitTime,
          position: 'aboveBar',
          color: t.realized_pnl_paise >= 0 ? '#34d399' : '#f87171',
          shape: 'arrowDown',
          text: `EXIT @ ${t.exit_price}`,
        });
      }
    }

    if (isMock && lines.length === 0 && marks.length === 0) {
      const mockMeta = mockChartData[activeSymbol];
      if (mockMeta) {
        return {
          priceLines: mockMeta.priceLines,
          markers: selectedTf !== '1D' ? mockMeta.markers : [],
        };
      }
    }

    marks.sort((a, b) => a.time - b.time);
    return { markers: marks, priceLines: lines };
  }, [activeSymbol, positions, tradeHistory, candles, selectedTf, isMock]);

  const latestDecision = useMemo(
    () => decisions.find((d) => d.symbol === activeSymbol),
    [decisions, activeSymbol]
  );

  const ind = chartRes?.indicators;
  const ltpStr = chartRes?.ltp ?? null;
  const ltpNum = ltpStr ? parseFloat(ltpStr) : null;
  const vwapNum = ind?.vwap ? parseFloat(ind.vwap) : null;
  const vwapRelation =
    ltpNum !== null && vwapNum !== null && Number.isFinite(ltpNum) && Number.isFinite(vwapNum)
      ? ltpNum >= vwapNum
        ? '(Above VWAP)'
        : '(Below VWAP)'
      : '';

  const rsiLabel =
    ind?.rsi_14 !== undefined && ind?.rsi_14 !== null
      ? `${ind.rsi_14.toFixed(1)} (${
          ind.rsi_14 >= 70 ? 'Overbought' : ind.rsi_14 <= 30 ? 'Oversold' : 'Neutral'
        })`
      : '—';

  const trendTone =
    ind?.trend === 'BULLISH'
      ? 'var(--gain)'
      : ind?.trend === 'BEARISH'
      ? 'var(--loss)'
      : 'var(--text-secondary)';

  const sourceBadge = formatSourceLabel(chartRes?.source);

  return (
    <div className="v-charts-view">
      {/* Control Strip */}
      <div className="panel" style={{ marginBottom: 'var(--space-3)' }}>
        <div className="v-charts-header">
          {/* Symbol Selector + Quick Pills */}
          <div className="v-charts-symbols">
            <select
              aria-label="Select NIFTY 50 symbol"
              className="v-chart-select"
              value={activeSymbol}
              onChange={(e) => handleSymbolChange(e.target.value)}
            >
              {!mockUniverse.some((u) => u.symbol === activeSymbol) && (
                <option value={activeSymbol}>{activeSymbol}</option>
              )}
              {mockUniverse.map((item) => (
                <option key={item.symbol} value={item.symbol}>
                  {item.symbol} — {item.name}
                </option>
              ))}
            </select>

            {quickSymbols.map((sym) => (
              <button
                key={sym}
                type="button"
                className={`v-chart-btn ${activeSymbol === sym ? 'is-active' : ''}`}
                onClick={() => handleSymbolChange(sym)}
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
              <strong className="tnum" style={{ color: 'var(--text-primary)' }}>
                {ltpStr ? `₹${ltpStr}` : '—'}
              </strong>
            </div>
            <div>
              <span className="v-stat-sub">HIGH:</span>
              <span className="tnum" style={{ color: 'var(--gain)' }}>
                {chartRes?.day_high ? `₹${chartRes.day_high}` : '—'}
              </span>
            </div>
            <div>
              <span className="v-stat-sub">LOW:</span>
              <span className="tnum" style={{ color: 'var(--loss)' }}>
                {chartRes?.day_low ? `₹${chartRes.day_low}` : '—'}
              </span>
            </div>
            <div>
              <span className="v-stat-sub">VOL:</span>
              <span className="tnum">
                {chartRes ? formatCompactVolume(chartRes.day_volume) : '—'}
              </span>
            </div>
            <span className="v-chart-source-badge tnum">
              {isFetching ? `${sourceBadge} · SYNC` : sourceBadge}
            </span>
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

      {/* Chart Area / Empty States */}
      {isLoading ? (
        <div className="v-chart-empty">
          Loading {activeSymbol} ({selectedTf}) candles…
        </div>
      ) : isError ? (
        <div className="v-chart-empty" style={{ color: 'var(--loss)' }}>
          Failed to load {activeSymbol} candles from backend.
        </div>
      ) : chartRes === null ? (
        <div className="v-chart-empty">
          Chart endpoint (<code>/api/v1/charts/candles</code>) is not yet available on the active backend deployment.
        </div>
      ) : candles.length === 0 ? (
        <div className="v-chart-empty">
          {selectedTf === '1m'
            ? `No 1m intraday candles available for ${activeSymbol} in the current session (NSE closed or before market open). Switch to 5m, 15m, or 1D for Neon history.`
            : `No historical or intraday candles recorded yet for ${activeSymbol}.`}
        </div>
      ) : (
        <CandleChart
          candles={candles}
          markers={showMarkers ? markers : []}
          priceLines={showMarkers ? priceLines : []}
          showVolume={showVolume}
          height={480}
        />
      )}

      {/* Technical Features & Indicators Bar */}
      <div className="panel" style={{ marginTop: 'var(--space-3)' }}>
        <div className="panel-header">
          <span className="panel-title">Technical Indicators &amp; Engine Signals ({activeSymbol})</span>
          <span className="tnum" style={{ color: 'var(--text-secondary)' }}>
            VIEWING {selectedTf.toUpperCase()} BARS
          </span>
        </div>
        <div className="panel-body">
          <div className="v-indicator-grid">
            <div className="v-indicator-item">
              <span className="v-indicator-label">EMA Stack (9 / 21)</span>
              {ind?.warmed_up ? (
                <span className="tnum" style={{ color: trendTone }}>
                  ₹{ind.ema_fast} / ₹{ind.ema_slow} ({ind.trend ?? 'NEUTRAL'})
                </span>
              ) : (
                <span className="tnum" style={{ color: 'var(--text-muted)' }}>
                  Warming up (&lt; 100 5m bars)
                </span>
              )}
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">RSI (14)</span>
              <span className="tnum">
                {ind?.warmed_up ? rsiLabel : 'Warming up (< 100 5m bars)'}
              </span>
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">ATR (14)</span>
              <span className="tnum">
                {ind?.warmed_up && ind.atr_14 ? `₹${ind.atr_14}` : '—'}
              </span>
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">20-Bar Avg Volume</span>
              <span className="tnum">
                {ind?.warmed_up && ind.volume_avg
                  ? formatCompactVolume(parseFloat(ind.volume_avg))
                  : '—'}
              </span>
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">VWAP Benchmark</span>
              <span className="tnum">
                {ind?.warmed_up && ind.vwap
                  ? `₹${ind.vwap} ${vwapRelation}`.trim()
                  : '—'}
              </span>
            </div>
            <div className="v-indicator-item">
              <span className="v-indicator-label">Latest Engine Signal</span>
              {latestDecision ? (
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
                  <Badge variant="strategy">{latestDecision.strategy}</Badge>
                  <span className="tnum" style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>
                    {latestDecision.action} · {latestDecision.risk_gate_result}
                  </span>
                </div>
              ) : (
                <span className="tnum" style={{ color: 'var(--text-muted)' }}>
                  Scanning
                </span>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
