export interface CandleItem {
  time: number; // Unix timestamp in seconds
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

export interface TradeMarkerItem {
  time: number;
  position: 'aboveBar' | 'belowBar' | 'inBar';
  color: string;
  shape: 'arrowUp' | 'arrowDown' | 'circle' | 'square';
  text: string;
}

export interface PriceLineItem {
  price: number;
  color: string;
  title: string;
}

// Generate realistic 5-minute intraday candles for a session starting at 09:15 IST
function generateIntradayCandles(
  basePrice: number,
  volatility: number,
  candleCount = 75
): CandleItem[] {
  const candles: CandleItem[] = [];
  let currentPrice = basePrice;
  const today = new Date();
  today.setHours(9, 15, 0, 0);
  const startTime = Math.floor(today.getTime() / 1000);

  for (let i = 0; i < candleCount; i++) {
    const time = startTime + i * 300; // 5 minutes = 300 seconds
    const delta = (Math.random() - 0.48) * volatility;
    const open = Number(currentPrice.toFixed(2));
    const close = Number((open + delta).toFixed(2));
    const wickHigh = Math.random() * (volatility * 0.4);
    const wickLow = Math.random() * (volatility * 0.4);
    const high = Number((Math.max(open, close) + wickHigh).toFixed(2));
    const low = Number((Math.min(open, close) - wickLow).toFixed(2));
    const volume = Math.floor(15000 + Math.random() * 45000);

    candles.push({ time, open, high, low, close, volume });
    currentPrice = close;
  }

  return candles;
}

const relianceCandles = generateIntradayCandles(2912.0, 4.5, 75);
const infyCandles = generateIntradayCandles(1838.0, 3.2, 75);
const hdfcCandles = generateIntradayCandles(1722.0, 2.8, 75);
const tcsCandles = generateIntradayCandles(4115.0, 5.5, 75);

export const mockChartData: Record<
  string,
  {
    candles: CandleItem[];
    markers: TradeMarkerItem[];
    priceLines: PriceLineItem[];
    ltp: string;
    dayHigh: string;
    dayLow: string;
    dayVolume: string;
  }
> = {
  RELIANCE: {
    candles: relianceCandles,
    markers: [
      {
        time: relianceCandles[13]?.time || Math.floor(new Date().setHours(10, 20, 0, 0) / 1000),
        position: 'belowBar',
        color: '#2da44e',
        shape: 'arrowUp',
        text: 'BUY @ 2918.40',
      },
    ],
    priceLines: [
      { price: 2986.0, color: '#2da44e', title: 'TARGET' },
      { price: 2918.4, color: '#d29922', title: 'ENTRY' },
      { price: 2884.1, color: '#cf222e', title: 'STOP LOSS' },
    ],
    ltp: '2945.10',
    dayHigh: '2952.80',
    dayLow: '2908.20',
    dayVolume: '3.42M',
  },
  INFY: {
    candles: infyCandles,
    markers: [
      {
        time: infyCandles[22]?.time || Math.floor(new Date().setHours(11, 5, 0, 0) / 1000),
        position: 'belowBar',
        color: '#2da44e',
        shape: 'arrowUp',
        text: 'BUY @ 1840.50',
      },
    ],
    priceLines: [
      { price: 1890.0, color: '#2da44e', title: 'TARGET' },
      { price: 1840.5, color: '#d29922', title: 'ENTRY' },
      { price: 1815.0, color: '#cf222e', title: 'STOP LOSS' },
    ],
    ltp: '1858.20',
    dayHigh: '1864.00',
    dayLow: '1832.10',
    dayVolume: '5.18M',
  },
  HDFCBANK: {
    candles: hdfcCandles,
    markers: [],
    priceLines: [],
    ltp: '1728.40',
    dayHigh: '1734.50',
    dayLow: '1715.00',
    dayVolume: '8.92M',
  },
  TCS: {
    candles: tcsCandles,
    markers: [],
    priceLines: [],
    ltp: '4142.60',
    dayHigh: '4158.00',
    dayLow: '4098.50',
    dayVolume: '1.74M',
  },
};

export type ChartTimeframe = '1m' | '5m' | '15m' | '1D';

export function buildMockChartResponse(
  symbol: string,
  timeframe: ChartTimeframe,
  fallbackBasePrice = 1500
): {
  candles: CandleItem[];
  ltp: string;
  day_high: string;
  day_low: string;
  day_volume: number;
} {
  const existing = mockChartData[symbol];
  const base5m = existing ? existing.candles : generateIntradayCandles(fallbackBasePrice, fallbackBasePrice * 0.0022, 75);
  const series = resampleCandles(base5m, timeframe);
  const lastClose = base5m[base5m.length - 1]?.close ?? fallbackBasePrice;
  const high = Math.max(...base5m.map((c) => c.high));
  const low = Math.min(...base5m.map((c) => c.low));
  const totalVol = base5m.reduce((sum, c) => sum + c.volume, 0);
  return {
    candles: series,
    ltp: existing?.ltp ?? lastClose.toFixed(2),
    day_high: existing?.dayHigh ?? high.toFixed(2),
    day_low: existing?.dayLow ?? low.toFixed(2),
    day_volume: totalVol,
  };
}

/** Resamples base 5-minute mock candles into 1m, 5m, 15m, or 1D series. */
export function resampleCandles(candles: CandleItem[], tf: ChartTimeframe): CandleItem[] {
  if (tf === '5m' || candles.length === 0) return candles;

  if (tf === '15m') {
    const out: CandleItem[] = [];
    for (let i = 0; i < candles.length; i += 3) {
      const slice = candles.slice(i, i + 3);
      out.push({
        time: slice[0].time,
        open: slice[0].open,
        high: Math.max(...slice.map((c) => c.high)),
        low: Math.min(...slice.map((c) => c.low)),
        close: slice[slice.length - 1].close,
        volume: slice.reduce((sum, c) => sum + c.volume, 0),
      });
    }
    return out;
  }

  if (tf === '1m') {
    const recent = candles.slice(-30);
    const out: CandleItem[] = [];
    const offsets = [0.22, -0.18, 0.45, -0.12];
    for (const bar of recent) {
      const span = Math.max(bar.high - bar.low, 0.2);
      const subVol = Math.max(100, Math.round(bar.volume / 5));
      let prev = bar.open;
      for (let m = 0; m < 5; m++) {
        const isLast = m === 4;
        const targetClose = isLast
          ? bar.close
          : Number(
              Math.min(bar.high, Math.max(bar.low, prev + (bar.close - bar.open) * 0.2 + offsets[m] * span * 0.35)).toFixed(2)
            );
        const hi = Number(Math.min(bar.high, Math.max(prev, targetClose) + span * 0.12).toFixed(2));
        const lo = Number(Math.max(bar.low, Math.min(prev, targetClose) - span * 0.12).toFixed(2));
        out.push({
          time: bar.time + m * 60,
          open: Number(prev.toFixed(2)),
          high: m === 2 ? bar.high : hi,
          low: m === 1 ? bar.low : lo,
          close: targetClose,
          volume: subVol,
        });
        prev = targetClose;
      }
    }
    return out;
  }

  // 1D: synthesize 20 daily sessions ending with today's session rollup
  const dayStart = candles[0].time;
  const lastClose = candles[candles.length - 1].close;
  const todayBar: CandleItem = {
    time: dayStart,
    open: candles[0].open,
    high: Math.max(...candles.map((c) => c.high)),
    low: Math.min(...candles.map((c) => c.low)),
    close: lastClose,
    volume: candles.reduce((sum, c) => sum + c.volume, 0),
  };

  const out: CandleItem[] = [];
  let cursor = candles[0].open;
  for (let d = 1; d <= 19; d++) {
    const drift = Math.sin(d * 1.3) * (lastClose * 0.008);
    const open = Number((cursor - drift).toFixed(2));
    const close = Number(cursor.toFixed(2));
    const range = Math.max(Math.abs(close - open) * 0.6, lastClose * 0.004);
    out.unshift({
      time: dayStart - d * 86400,
      open,
      high: Number((Math.max(open, close) + range).toFixed(2)),
      low: Number((Math.min(open, close) - range).toFixed(2)),
      close,
      volume: Math.round(todayBar.volume * (0.8 + ((d % 4) * 0.12))),
    });
    cursor = open;
  }
  out.push(todayBar);
  return out;
}
