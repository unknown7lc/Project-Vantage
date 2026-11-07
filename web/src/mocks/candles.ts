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
  // Today 09:15 IST
  const today = new Date();
  today.setHours(9, 15, 0, 0);
  const startTime = Math.floor(today.getTime() / 1000);

  for (let i = 0; i < candleCount; i++) {
    const time = startTime + i * 300; // 5 minutes = 300 seconds
    const delta = (Math.random() - 0.48) * volatility;
    const open = Math.round(currentPrice * 100) / 100;
    const close = Math.round((open + delta) * 100) / 100;
    const high = Math.round(Math.max(open, close) + Math.random() * (volatility * 0.5) * 100) / 100;
    const low = Math.round(Math.min(open, close) - Math.random() * (volatility * 0.5) * 100) / 100;
    const volume = Math.floor(15000 + Math.random() * 45000);

    candles.push({ time, open, high, low, close, volume });
    currentPrice = close;
  }

  return candles;
}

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
    candles: generateIntradayCandles(2910.0, 4.5, 75),
    markers: [
      {
        time: Math.floor(new Date().setHours(10, 20, 0, 0) / 1000),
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
    candles: generateIntradayCandles(1835.0, 3.2, 75),
    markers: [
      {
        time: Math.floor(new Date().setHours(11, 5, 0, 0) / 1000),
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
    candles: generateIntradayCandles(1720.0, 2.8, 75),
    markers: [],
    priceLines: [],
    ltp: '1728.40',
    dayHigh: '1734.50',
    dayLow: '1715.00',
    dayVolume: '8.92M',
  },
  TCS: {
    candles: generateIntradayCandles(4110.0, 6.0, 75),
    markers: [],
    priceLines: [],
    ltp: '4142.60',
    dayHigh: '4158.00',
    dayLow: '4098.50',
    dayVolume: '1.74M',
  },
};

