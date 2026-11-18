import { useState } from 'react';
import type { NewsItem, NewsEventType, SentimentLabel, MaterialityLevel } from '../types/api';
import { isMockApiMode } from '../utils/operatorAuth';
import { mockNews } from '../mocks/fixtures';
import './NewsView.css';

interface NewsViewProps {
  news?: NewsItem[];
  onUpdateNews?: (news: NewsItem[]) => void;
  canMutate?: () => boolean;
}

const EVENT_OPTIONS: ('ALL' | NewsEventType)[] = ['ALL', 'EARNINGS', 'CONTRACT_WIN', 'REGULATORY', 'MACRO'];
const SENTIMENT_OPTIONS: ('ALL' | SentimentLabel)[] = ['ALL', 'BULLISH', 'BEARISH', 'NEUTRAL'];
const MATERIALITY_OPTIONS: ('ALL' | MaterialityLevel)[] = ['ALL', 'HIGH', 'MEDIUM', 'LOW'];

interface IngestTemplate {
  category: NewsEventType;
  sentiment: SentimentLabel;
  score: number;
  materiality: MaterialityLevel;
  source: 'NSE' | 'Reuters' | 'Bloomberg';
  getHeadline: (sym: string) => string;
}

const INGEST_TEMPLATES: IngestTemplate[] = [
  {
    category: 'CONTRACT_WIN',
    sentiment: 'BULLISH',
    score: 0.79,
    materiality: 'HIGH',
    source: 'Bloomberg',
    getHeadline: (sym) => `${sym} secures ₹3,200 Cr turnkey commercial execution mandate from consortium of international infrastructure funds`,
  },
  {
    category: 'EARNINGS',
    sentiment: 'BULLISH',
    score: 0.86,
    materiality: 'HIGH',
    source: 'NSE',
    getHeadline: (sym) => `${sym} Q3 operating profit beats street consensus by 14.8%; consolidated EBITDA margin expands 160 bps`,
  },
  {
    category: 'REGULATORY',
    sentiment: 'BEARISH',
    score: -0.74,
    materiality: 'HIGH',
    source: 'Reuters',
    getHeadline: (sym) => `SEBI issues preliminary inquiry into ${sym} algorithmic order routing latency; compliance review underway`,
  },
  {
    category: 'MACRO',
    sentiment: 'BEARISH',
    score: -0.52,
    materiality: 'MEDIUM',
    source: 'Reuters',
    getHeadline: (sym) => `Import tariff escalation and currency volatility pose near-term operating cost hurdles for ${sym} supply chain`,
  },
  {
    category: 'CONTRACT_WIN',
    sentiment: 'BULLISH',
    score: 0.65,
    materiality: 'MEDIUM',
    source: 'NSE',
    getHeadline: (sym) => `${sym} signs multi-year software and cloud infrastructure modernization pact with domestic retail major`,
  },
  {
    category: 'EARNINGS',
    sentiment: 'BEARISH',
    score: -0.62,
    materiality: 'HIGH',
    source: 'Bloomberg',
    getHeadline: (sym) => `${sym} reports 8% contraction in sequential revenue realization as client discretionary project spending slows`,
  },
  {
    category: 'MACRO',
    sentiment: 'NEUTRAL',
    score: 0.04,
    materiality: 'LOW',
    source: 'Bloomberg',
    getHeadline: (sym) => `Domestic institutional funds increase portfolio weight in ${sym} following semi-annual NIFTY index rebalancing review`,
  },
  {
    category: 'REGULATORY',
    sentiment: 'BULLISH',
    score: 0.71,
    materiality: 'HIGH',
    source: 'NSE',
    getHeadline: (sym) => `Ministry of Commerce approves duty drawback and export incentive enhancement benefiting ${sym} domestic production units`,
  },
  {
    category: 'EARNINGS',
    sentiment: 'NEUTRAL',
    score: 0.12,
    materiality: 'LOW',
    source: 'Reuters',
    getHeadline: (sym) => `${sym} management maintains full-year revenue growth outlook in post-earnings investor interaction`,
  },
  {
    category: 'REGULATORY',
    sentiment: 'BEARISH',
    score: -0.81,
    materiality: 'HIGH',
    source: 'Reuters',
    getHeadline: (sym) => `Customs appellate tribunal upholds ₹420 Cr retrospective excise demand against ${sym}; interim stay requested`,
  },
];

export function NewsView({ news, onUpdateNews, canMutate }: NewsViewProps) {
  const isMock = isMockApiMode();
  const [localItems, setLocalItems] = useState<NewsItem[] | null>(null);
  const items = news ?? localItems ?? (isMock ? mockNews : []);
  const [selectedSymbol, setSelectedSymbol] = useState<string>('ALL');
  const [selectedEvent, setSelectedEvent] = useState<'ALL' | NewsEventType>('ALL');
  const [selectedSentiment, setSelectedSentiment] = useState<'ALL' | SentimentLabel>('ALL');
  const [selectedMateriality, setSelectedMateriality] = useState<'ALL' | MaterialityLevel>('ALL');
  const [search, setSearch] = useState<string>('');
  const [visibleCount, setVisibleCount] = useState<number>(25);
  const [toast, setToast] = useState<string | null>(null);

  // Sync when prop updates
  const updateList = (newItems: NewsItem[]) => {
    if (canMutate && !canMutate()) return;
    setLocalItems(newItems);
    onUpdateNews?.(newItems);
  };

  // Compute dynamic ticker symbols list & frequency
  const tickerCounts = items.reduce<Record<string, number>>((acc, n) => {
    const sym = n.ticker.toUpperCase();
    acc[sym] = (acc[sym] || 0) + 1;
    return acc;
  }, {});

  const uniqueTickers = Object.keys(tickerCounts).sort();

  // Top 7 most frequent tickers for high-speed one-click access
  const topTickers = Object.entries(tickerCounts)
    .sort((a, b) => b[1] - a[1])
    .slice(0, 7)
    .map(([sym]) => sym)
    .sort();

  // If a user selects a ticker from dropdown that isn't in topTickers, include it in the chip bar
  const quickChips = [
    'ALL',
    ...topTickers,
    ...(selectedSymbol !== 'ALL' && !topTickers.includes(selectedSymbol) ? [selectedSymbol] : []),
  ];

  // Compute market polarity stats
  const totalCount = items.length;
  const bullishCount = items.filter((n) => n.sentiment_label === 'BULLISH').length;
  const bearishCount = items.filter((n) => n.sentiment_label === 'BEARISH').length;
  const neutralCount = items.filter((n) => n.sentiment_label === 'NEUTRAL').length;
  const highMaterialityCount = items.filter((n) => n.materiality === 'HIGH').length;

  const avgSentiment = totalCount > 0
    ? items.reduce((sum, n) => sum + n.sentiment_score, 0) / totalCount
    : 0;

  // Convert avgSentiment (-1.0 to +1.0) into percentage for gauge marker (0% to 100%)
  const gaugePercent = Math.min(Math.max(((avgSentiment + 1) / 2) * 100, 2), 98);

  // Simulate breaking news ingestion across broader NIFTY 50 universe with varied headlines
  const handleSimulateBreakingNews = () => {
    const symbols = [
      'RELIANCE', 'INFY', 'TCS', 'HDFCBANK', 'ICICIBANK',
      'TATAMOTORS', 'SBIN', 'LT', 'BHARTIARTL', 'MARUTI',
      'ITC', 'HINDUNILVR', 'TATASTEEL', 'KOTAKBANK', 'BAJFINANCE',
    ];
    const randomSymbol = symbols[Math.floor(Math.random() * symbols.length)];
    const tpl = INGEST_TEMPLATES[Math.floor(Math.random() * INGEST_TEMPLATES.length)];

    const mockIngest: NewsItem = {
      id: `news_${Date.now().toString().slice(-4)}`,
      headline: tpl.getHeadline(randomSymbol),
      source: tpl.source,
      timestamp: new Date().toISOString(),
      ticker: randomSymbol,
      sentiment_score: tpl.score,
      sentiment_label: tpl.sentiment,
      materiality: tpl.materiality,
      event_type: tpl.category,
    };

    const updated = [mockIngest, ...items];
    updateList(updated);
    setToast(
      `LIVE STREAM INGESTED: [${tpl.source}] ${randomSymbol} scored ${tpl.score >= 0 ? `+${tpl.score}` : tpl.score} ${tpl.sentiment} (${tpl.materiality} materiality).`
    );
    setTimeout(() => setToast(null), 5000);
  };

  const handleResetFilters = () => {
    setSelectedSymbol('ALL');
    setSelectedEvent('ALL');
    setSelectedSentiment('ALL');
    setSelectedMateriality('ALL');
    setSearch('');
  };

  const hasActiveFilters =
    selectedSymbol !== 'ALL' ||
    selectedEvent !== 'ALL' ||
    selectedSentiment !== 'ALL' ||
    selectedMateriality !== 'ALL' ||
    search.trim() !== '';

  // Filter items
  const q = search.toLowerCase();
  const filteredNews = items.filter((item) => {
    const matchSymbol = selectedSymbol === 'ALL' || item.ticker.toUpperCase() === selectedSymbol.toUpperCase();
    const matchEvent = selectedEvent === 'ALL' || item.event_type === selectedEvent;
    const matchSentiment = selectedSentiment === 'ALL' || item.sentiment_label === selectedSentiment;
    const matchMateriality = selectedMateriality === 'ALL' || item.materiality === selectedMateriality;
    const matchQuery =
      item.headline.toLowerCase().includes(q) ||
      item.ticker.toLowerCase().includes(q) ||
      item.source.toLowerCase().includes(q);

    return matchSymbol && matchEvent && matchSentiment && matchMateriality && matchQuery;
  });

  const latestHeadline = items.length > 0 ? items[0] : null;

  return (
    <div className="v-news-view">
      {/* Toast Notification */}
      {toast && (
        <div style={{
          backgroundColor: 'var(--bg-surface-elevated)',
          border: '1px solid var(--accent)',
          color: 'var(--text-primary)',
          padding: '8px 12px',
          borderRadius: '2px',
          fontFamily: 'var(--font-mono)',
          fontSize: '11px',
          display: 'flex',
          justifyContent: 'space-between',
        }}>
          <span>{toast}</span>
          <button
            type="button"
            onClick={() => setToast(null)}
            style={{ background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer' }}
          >
            ✕
          </button>
        </div>
      )}

      {/* 1. Market Sentiment Polarity Gauge & KPI Summary */}
      <div className="v-news-summary-grid">
        {/* Polarity Gauge Card */}
        <div className="v-polarity-card">
          <div className="v-polarity-header">
            <span className="v-news-stat-label">Market Polarity Gauge</span>
            <span
              className="v-polarity-score tnum"
              style={{
                color: avgSentiment > 0.15 ? 'var(--gain)' : avgSentiment < -0.15 ? 'var(--loss)' : 'var(--text-primary)',
              }}
            >
              {avgSentiment >= 0 ? `+${avgSentiment.toFixed(2)}` : avgSentiment.toFixed(2)}
            </span>
          </div>

          <div className="v-polarity-bar-container">
            <div className="v-polarity-track">
              <div className="v-polarity-center-line" />
              <div
                className="v-polarity-marker"
                style={{ left: `${gaugePercent}%` }}
                title={`Composite Polarity: ${avgSentiment.toFixed(2)}`}
              />
            </div>
            <div className="v-polarity-labels">
              <span>BEARISH (-1.0)</span>
              <span>NEUTRAL (0.0)</span>
              <span>BULLISH (+1.0)</span>
            </div>
          </div>

          <span className="v-news-stat-sub tnum">
            LLM Signal Fusion v2 · {totalCount} Processed Headlines
          </span>
        </div>

        {/* Bullish Count */}
        <div
          className={`v-news-stat-card is-clickable ${selectedSentiment === 'BULLISH' ? 'is-selected' : ''}`}
          onClick={() => {
            setSelectedSentiment((prev) => (prev === 'BULLISH' ? 'ALL' : 'BULLISH'));
            setSelectedMateriality('ALL');
          }}
          title="Click to filter Bullish headlines"
          style={{ cursor: 'pointer' }}
        >
          <span className="v-news-stat-label">Bullish Dispatches</span>
          <div className="v-news-stat-val tnum" style={{ color: 'var(--gain)' }}>
            {bullishCount}
          </div>
          <span className="v-news-stat-sub tnum">
            {totalCount > 0 ? `${((bullishCount / totalCount) * 100).toFixed(0)}% of feed · click to filter` : '0%'}
          </span>
        </div>

        {/* Bearish Count */}
        <div
          className={`v-news-stat-card is-clickable ${selectedSentiment === 'BEARISH' ? 'is-selected' : ''}`}
          onClick={() => {
            setSelectedSentiment((prev) => (prev === 'BEARISH' ? 'ALL' : 'BEARISH'));
            setSelectedMateriality('ALL');
          }}
          title="Click to filter Bearish headlines"
          style={{ cursor: 'pointer' }}
        >
          <span className="v-news-stat-label">Bearish Alerts</span>
          <div className="v-news-stat-val tnum" style={{ color: 'var(--loss)' }}>
            {bearishCount}
          </div>
          <span className="v-news-stat-sub tnum">
            {totalCount > 0 ? `${((bearishCount / totalCount) * 100).toFixed(0)}% of feed · click to filter` : '0%'}
          </span>
        </div>

        {/* Neutral Count */}
        <div
          className={`v-news-stat-card is-clickable ${selectedSentiment === 'NEUTRAL' ? 'is-selected' : ''}`}
          onClick={() => {
            setSelectedSentiment((prev) => (prev === 'NEUTRAL' ? 'ALL' : 'NEUTRAL'));
            setSelectedMateriality('ALL');
          }}
          title="Click to filter Neutral headlines"
          style={{ cursor: 'pointer' }}
        >
          <span className="v-news-stat-label">Neutral / Macro</span>
          <div className="v-news-stat-val tnum" style={{ color: 'var(--neutral)' }}>
            {neutralCount}
          </div>
          <span className="v-news-stat-sub tnum">Factual Dispatches · click to filter</span>
        </div>

        {/* High Materiality / Shock Risk */}
        <div
          className={`v-news-stat-card is-clickable ${selectedMateriality === 'HIGH' ? 'is-selected' : ''}`}
          onClick={() => {
            setSelectedMateriality((prev) => (prev === 'HIGH' ? 'ALL' : 'HIGH'));
            setSelectedSentiment('ALL');
          }}
          title="Click to filter High Materiality headlines"
          style={{ cursor: 'pointer' }}
        >
          <span className="v-news-stat-label">High Materiality</span>
          <div className="v-news-stat-val tnum" style={{ color: 'var(--warning)' }}>
            {highMaterialityCount}
          </div>
          <span className="v-news-stat-sub tnum">RC-10 News-Shock · click to filter</span>
        </div>
      </div>

      {/* 2. Top Breaking News Ribbon */}
      {latestHeadline && (
        <div className="v-news-ticker-ribbon">
          <span className="v-ticker-tag">LATEST DISPATCH</span>
          <span className="tnum" style={{ color: 'var(--text-muted)' }}>
            [{latestHeadline.source}] {latestHeadline.ticker}:
          </span>
          <span className="v-ticker-text">{latestHeadline.headline}</span>
          <span
            className="tnum"
            style={{
              fontWeight: 700,
              color: latestHeadline.sentiment_score >= 0 ? 'var(--gain)' : 'var(--loss)',
            }}
          >
            {latestHeadline.sentiment_score >= 0 ? `+${latestHeadline.sentiment_score.toFixed(2)}` : latestHeadline.sentiment_score.toFixed(2)}
          </span>
        </div>
      )}

      {/* 3. Filter Toolbar */}
      <div className="v-news-toolbar">
        {/* Row 1: Symbol & Sentiment Filters */}
        <div className="v-news-filter-row">
          <div className="v-news-filter-group">
            <span className="v-news-filter-label">Symbol:</span>
            {quickChips.map((sym) => (
              <button
                key={sym}
                type="button"
                className={`v-news-chip-btn ${selectedSymbol === sym ? 'is-active' : ''}`}
                onClick={() => setSelectedSymbol(selectedSymbol === sym && sym !== 'ALL' ? 'ALL' : sym)}
              >
                {sym}
              </button>
            ))}

            {/* Scalable dropdown for full universe access */}
            <select
              value={selectedSymbol}
              onChange={(e) => setSelectedSymbol(e.target.value)}
              className={`v-news-select ${selectedSymbol !== 'ALL' && !topTickers.includes(selectedSymbol) ? 'is-active' : ''}`}
              title="Filter by any ticker in the NIFTY universe"
            >
              <option value="ALL">All Tickers ({uniqueTickers.length})</option>
              {uniqueTickers.map((t) => (
                <option key={t} value={t}>
                  {t} ({tickerCounts[t] || 0})
                </option>
              ))}
            </select>
          </div>

          <div className="v-news-filter-group">
            <span className="v-news-filter-label">Sentiment:</span>
            {SENTIMENT_OPTIONS.map((sent) => (
              <button
                key={sent}
                type="button"
                className={`v-news-chip-btn ${selectedSentiment === sent ? 'is-active' : ''}`}
                onClick={() => setSelectedSentiment(selectedSentiment === sent && sent !== 'ALL' ? 'ALL' : sent)}
              >
                {sent}
              </button>
            ))}
          </div>
        </div>

        {/* Row 2: Event Type, Materiality, Search & Actions */}
        <div className="v-news-filter-row">
          <div className="v-news-filter-group">
            <span className="v-news-filter-label">Event:</span>
            {EVENT_OPTIONS.map((evt) => (
              <button
                key={evt}
                type="button"
                className={`v-news-chip-btn ${selectedEvent === evt ? 'is-active' : ''}`}
                onClick={() => setSelectedEvent(selectedEvent === evt && evt !== 'ALL' ? 'ALL' : evt)}
              >
                {evt}
              </button>
            ))}

            <span className="v-news-filter-label" style={{ marginLeft: '8px' }}>Impact:</span>
            {MATERIALITY_OPTIONS.map((mat) => (
              <button
                key={mat}
                type="button"
                className={`v-news-chip-btn ${selectedMateriality === mat ? 'is-active' : ''}`}
                onClick={() => setSelectedMateriality(selectedMateriality === mat && mat !== 'ALL' ? 'ALL' : mat)}
              >
                {mat}
              </button>
            ))}
          </div>

          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            {hasActiveFilters && (
              <button
                type="button"
                className="v-news-chip-btn"
                style={{
                  backgroundColor: 'var(--loss-subtle)',
                  borderColor: 'var(--loss-border)',
                  color: 'var(--loss)',
                  fontWeight: 600,
                }}
                onClick={handleResetFilters}
                title="Reset all active filters"
              >
                ✕ RESET FILTERS
              </button>
            )}

            <input
              type="text"
              placeholder="Search headline or keyword..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="v-news-search-input"
            />

            {isMock && (
              <button
                type="button"
                className="v-btn-simulate-news"
                onClick={handleSimulateBreakingNews}
                title="Simulate incoming real-time news stream item"
              >
                <span>+ SIMULATE INGEST</span>
              </button>
            )}
          </div>
        </div>
      </div>

      {/* 4. Real-Time Scored News Stream */}
      <div className="panel">
        <div className="panel-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <span className="panel-title">M5 Ingestion &amp; M6 Scored News Stream</span>
          <span className="tnum" style={{ color: 'var(--text-secondary)' }}>
            SHOWING {filteredNews.length} OF {items.length} HEADLINES
          </span>
        </div>

        <div className="panel-body" style={{ padding: 'var(--space-3)' }}>
          {filteredNews.length > 0 ? (
            <div className="v-news-stream">
              {filteredNews.slice(0, visibleCount).map((item) => {
                const isBullish = item.sentiment_label === 'BULLISH';
                const isBearish = item.sentiment_label === 'BEARISH';
                const sentimentClass = isBullish ? 'is-bullish' : isBearish ? 'is-bearish' : 'is-neutral';

                // Determine signal impact annotation based on Section 7.6 / WP-43/WP-45 rules
                let impactNote = 'Neutral drift';
                if (item.sentiment_score >= 0.70 && item.materiality === 'HIGH') {
                  impactNote = 'Signal Fusion Boost: +0.16 conviction boost';
                } else if (item.sentiment_score >= 0.50) {
                  impactNote = 'Signal Fusion: Favorable fundamental alignment';
                } else if (item.sentiment_score <= -0.70 && item.materiality === 'HIGH') {
                  impactNote = 'RC-10 News-Shock Breaker: Freezes new long entries for 30m';
                } else if (item.sentiment_score < 0) {
                  impactNote = 'Risk Filter: Entry conviction penalized';
                }

                const dateFormatted = new Date(item.timestamp).toLocaleTimeString('en-IN', {
                  timeZone: 'Asia/Kolkata',
                  hour12: false,
                });

                return (
                  <article key={item.id} className={`v-news-card ${sentimentClass}`}>
                    <div className="v-news-card-header">
                      <div className="v-news-meta-left">
                        <button
                          type="button"
                          className="v-news-ticker-badge"
                          onClick={() => setSelectedSymbol(item.ticker)}
                          title={`Filter by ${item.ticker}`}
                        >
                          {item.ticker}
                        </button>
                        <span className="v-news-source-badge">{item.source}</span>
                        <span className="tnum" style={{ fontSize: '10px', color: 'var(--text-muted)' }}>
                          {item.id}
                        </span>
                      </div>
                      <span className="v-news-timestamp tnum">{dateFormatted} IST</span>
                    </div>

                    <p className="v-news-headline">{item.headline}</p>

                    <div className="v-news-card-footer">
                      <div className="v-news-chips-row">
                        {/* Sentiment Chip */}
                        <span
                          className={`v-sentiment-chip ${item.sentiment_label.toLowerCase()}`}
                          title={`Raw sentiment score: ${item.sentiment_score}`}
                        >
                          <span>{item.sentiment_label}</span>
                          <span className="tnum">
                            {item.sentiment_score >= 0 ? `+${item.sentiment_score.toFixed(2)}` : item.sentiment_score.toFixed(2)}
                          </span>
                        </span>

                        {/* Materiality Chip */}
                        <span className={`v-materiality-chip ${item.materiality.toLowerCase()}`}>
                          {item.materiality} MATERIALITY
                        </span>

                        {/* Event Type Chip */}
                        <span className="v-event-chip">
                          {item.event_type.replace('_', ' ')}
                        </span>
                      </div>

                      <div className="v-news-signal-impact">
                        <span>Bot Impact:</span>
                        <strong>{impactNote}</strong>
                      </div>
                    </div>
                  </article>
                );
              })}

              {filteredNews.length > visibleCount && (
                <button
                  type="button"
                  className="v-btn-load-more"
                  onClick={() => setVisibleCount((prev) => prev + 25)}
                  style={{
                    backgroundColor: 'var(--bg-surface-elevated)',
                    border: '1px solid var(--border-subtle)',
                    color: 'var(--accent)',
                    fontFamily: 'var(--font-mono)',
                    fontSize: '11px',
                    padding: '8px 12px',
                    borderRadius: '2px',
                    cursor: 'pointer',
                    textAlign: 'center',
                    marginTop: '8px',
                    letterSpacing: '0.04em',
                  }}
                >
                  LOAD MORE DISPATCHES ({filteredNews.length - visibleCount} REMAINING)
                </button>
              )}
            </div>
          ) : (
            <div style={{ padding: '36px', textAlign: 'center', color: 'var(--text-muted)' }}>
              No financial news items matched your current filter criteria.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

