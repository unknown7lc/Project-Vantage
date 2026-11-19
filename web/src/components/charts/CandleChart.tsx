import { useEffect, useRef, useState } from 'react';
import {
  createChart,
  ColorType,
  CandlestickSeries,
  HistogramSeries,
  LineStyle,
  TickMarkType,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type Time,
  type UTCTimestamp,
} from 'lightweight-charts';
import type { CandleItem, TradeMarkerItem, PriceLineItem } from '../../mocks/candles';
import './CandleChart.css';

interface CandleChartProps {
  candles: CandleItem[];
  markers?: TradeMarkerItem[];
  priceLines?: PriceLineItem[];
  showVolume?: boolean;
  height?: number;
}

const istDateTimeFmt = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  day: '2-digit',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

const istTimeFmt = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

const istDateFmt = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  day: '2-digit',
  month: 'short',
});

const istMonthFmt = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  month: 'short',
});

const istYearFmt = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  year: 'numeric',
});

function timeToMs(t: Time): number | null {
  if (typeof t === 'number') return t * 1000;
  if (typeof t === 'object' && 'year' in t) {
    return Date.UTC(t.year, t.month - 1, t.day);
  }
  return null;
}

function formatIstCrosshairTime(time: Time): string {
  const ms = timeToMs(time);
  if (ms === null) return String(time);
  return `${istDateTimeFmt.format(new Date(ms))} IST`;
}

function formatIstTickMark(time: Time, tickMarkType: TickMarkType): string | null {
  const ms = timeToMs(time);
  if (ms === null) return null;
  const d = new Date(ms);
  if (tickMarkType === TickMarkType.Year) return istYearFmt.format(d);
  if (tickMarkType === TickMarkType.Month) return istMonthFmt.format(d);
  if (tickMarkType === TickMarkType.DayOfMonth) return istDateFmt.format(d);
  return istTimeFmt.format(d);
}

export function CandleChart({
  candles,
  markers = [],
  priceLines = [],
  showVolume = true,
  height = 460,
}: CandleChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const [isLight, setIsLight] = useState<boolean>(
    () => typeof document !== 'undefined' && document.documentElement.dataset.theme === 'light'
  );

  useEffect(() => {
    const observer = new MutationObserver(() => {
      setIsLight(document.documentElement.dataset.theme === 'light');
    });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    const candleSeries = candleSeriesRef.current;
    if (!chart || !candleSeries) return;

    chart.applyOptions({
      layout: {
        background: { type: ColorType.Solid, color: isLight ? '#ffffff' : '#0e0e11' },
        textColor: isLight ? '#52525b' : '#a1a1aa',
      },
      grid: {
        vertLines: { color: isLight ? 'rgba(9, 9, 11, 0.06)' : 'rgba(255, 255, 255, 0.05)' },
        horzLines: { color: isLight ? 'rgba(9, 9, 11, 0.06)' : 'rgba(255, 255, 255, 0.05)' },
      },
      crosshair: {
        vertLine: {
          color: isLight ? '#4f46e5' : '#818cf8',
          labelBackgroundColor: isLight ? '#e6e6eb' : '#1f1f26',
        },
        horzLine: {
          color: isLight ? '#4f46e5' : '#818cf8',
          labelBackgroundColor: isLight ? '#e6e6eb' : '#1f1f26',
        },
      },
      timeScale: {
        borderColor: isLight ? 'rgba(9, 9, 11, 0.1)' : 'rgba(255, 255, 255, 0.08)',
      },
      rightPriceScale: {
        borderColor: isLight ? 'rgba(9, 9, 11, 0.1)' : 'rgba(255, 255, 255, 0.08)',
      },
    });

    candleSeries.applyOptions({
      upColor: isLight ? '#15803d' : '#34d399',
      downColor: isLight ? '#dc2626' : '#f87171',
      wickUpColor: isLight ? '#15803d' : '#34d399',
      wickDownColor: isLight ? '#dc2626' : '#f87171',
    });
  }, [isLight]);

  useEffect(() => {
    if (!containerRef.current) return;
    const initialLight = document.documentElement.dataset.theme === 'light';

    const chart = createChart(containerRef.current, {
      width: containerRef.current.clientWidth,
      height: height,
      layout: {
        background: { type: ColorType.Solid, color: initialLight ? '#ffffff' : '#0e0e11' },
        textColor: initialLight ? '#52525b' : '#a1a1aa',
        fontFamily: "'Inter', -apple-system, BlinkMacSystemFont, sans-serif",
        fontSize: 11,
      },
      localization: {
        timeFormatter: formatIstCrosshairTime,
      },
      grid: {
        vertLines: { color: initialLight ? 'rgba(9, 9, 11, 0.06)' : 'rgba(255, 255, 255, 0.05)' },
        horzLines: { color: initialLight ? 'rgba(9, 9, 11, 0.06)' : 'rgba(255, 255, 255, 0.05)' },
      },
      crosshair: {
        vertLine: {
          color: initialLight ? '#4f46e5' : '#818cf8',
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: initialLight ? '#e6e6eb' : '#1f1f26',
        },
        horzLine: {
          color: initialLight ? '#4f46e5' : '#818cf8',
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: initialLight ? '#e6e6eb' : '#1f1f26',
        },
      },
      timeScale: {
        borderColor: initialLight ? 'rgba(9, 9, 11, 0.1)' : 'rgba(255, 255, 255, 0.08)',
        timeVisible: true,
        secondsVisible: false,
        tickMarkFormatter: formatIstTickMark,
      },
      rightPriceScale: {
        borderColor: initialLight ? 'rgba(9, 9, 11, 0.1)' : 'rgba(255, 255, 255, 0.08)',
        autoScale: true,
      },
    });

    chartRef.current = chart;

    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: initialLight ? '#15803d' : '#34d399',
      downColor: initialLight ? '#dc2626' : '#f87171',
      borderVisible: false,
      wickUpColor: initialLight ? '#15803d' : '#34d399',
      wickDownColor: initialLight ? '#dc2626' : '#f87171',
    });
    candleSeriesRef.current = candleSeries;

    if (candles.length > 0) {
      const formattedCandles = candles.map((c) => ({
        time: c.time as UTCTimestamp,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      }));
      candleSeries.setData(formattedCandles);

      if (showVolume) {
        const volumeSeries = chart.addSeries(HistogramSeries, {
          priceFormat: { type: 'volume' },
          priceScaleId: '',
        });

        volumeSeries.priceScale().applyOptions({
          scaleMargins: {
            top: 0.8,
            bottom: 0,
          },
        });

        const formattedVolume = candles.map((c) => ({
          time: c.time as UTCTimestamp,
          value: c.volume,
          color: c.close >= c.open ? 'rgba(63, 185, 80, 0.25)' : 'rgba(248, 81, 73, 0.25)',
        }));
        volumeSeries.setData(formattedVolume);
      }

      if (markers.length > 0) {
        const sortedMarkers = [...markers].sort((a, b) => a.time - b.time);
        createSeriesMarkers(
          candleSeries,
          sortedMarkers.map((m) => ({
            time: m.time as UTCTimestamp,
            position: m.position,
            color: m.color,
            shape: m.shape,
            text: m.text,
          }))
        );
      }

      priceLines.forEach((pl) => {
        candleSeries.createPriceLine({
          price: pl.price,
          color: pl.color,
          lineWidth: 1,
          lineStyle: LineStyle.Dashed,
          axisLabelVisible: true,
          title: pl.title,
        });
      });

      chart.timeScale().fitContent();
    }

    const resizeObserver = new ResizeObserver((entries) => {
      if (!entries || entries.length === 0 || !entries[0].contentRect) return;
      const { width } = entries[0].contentRect;
      chart.applyOptions({ width });
    });
    resizeObserver.observe(containerRef.current);

    return () => {
      resizeObserver.disconnect();
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
    };
  }, [candles, markers, priceLines, showVolume, height]);

  return (
    <div className="v-candle-chart-container">
      <div ref={containerRef} className="v-candle-chart-canvas" />
    </div>
  );
}
