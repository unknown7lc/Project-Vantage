import { useEffect, useRef } from 'react';
import {
  createChart,
  ColorType,
  CandlestickSeries,
  HistogramSeries,
  LineStyle,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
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

  useEffect(() => {
    if (!containerRef.current) return;

    // Initialize TradingView Lightweight Chart matching Direction A (Warm Amber Terminal)
    const chart = createChart(containerRef.current, {
      width: containerRef.current.clientWidth,
      height: height,
      layout: {
        background: { type: ColorType.Solid, color: '#0c0e12' },
        textColor: '#8b949e',
        fontFamily: "'JetBrains Mono', 'SF Mono', 'Roboto Mono', Menlo, monospace",
        fontSize: 11,
      },
      grid: {
        vertLines: { color: '#171c26' },
        horzLines: { color: '#171c26' },
      },
      crosshair: {
        vertLine: {
          color: '#d29922',
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: '#1a202c',
        },
        horzLine: {
          color: '#d29922',
          width: 1,
          style: LineStyle.Dashed,
          labelBackgroundColor: '#1a202c',
        },
      },
      timeScale: {
        borderColor: '#232936',
        timeVisible: true,
        secondsVisible: false,
      },
      rightPriceScale: {
        borderColor: '#232936',
        autoScale: true,
      },
    });

    chartRef.current = chart;

    // 1. Candlestick Series (accessible gain/loss)
    const candleSeries = chart.addSeries(CandlestickSeries, {
      upColor: '#3fb950',
      downColor: '#f85149',
      borderVisible: false,
      wickUpColor: '#3fb950',
      wickDownColor: '#f85149',
    });
    candleSeriesRef.current = candleSeries;

    const formattedCandles = candles.map((c) => ({
      time: c.time as UTCTimestamp,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    }));
    candleSeries.setData(formattedCandles);

    // 2. Volume Histogram Series (Overlay on lower 20%)
    if (showVolume) {
      const volumeSeries = chart.addSeries(HistogramSeries, {
        priceFormat: { type: 'volume' },
        priceScaleId: '', // Overlay scale so it does not distort candlestick price axis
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

    // 3. Trade Entry / Exit Markers
    if (markers.length > 0) {
      createSeriesMarkers(
        candleSeries,
        markers.map((m) => ({
          time: m.time as UTCTimestamp,
          position: m.position,
          color: m.color,
          shape: m.shape,
          text: m.text,
        }))
      );
    }

    // 4. Stop Loss / Target / Entry Price Lines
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

    // Auto resize handling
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
    };
  }, [candles, markers, priceLines, showVolume, height]);

  return (
    <div className="v-candle-chart-container">
      <div ref={containerRef} className="v-candle-chart-canvas" />
    </div>
  );
}

