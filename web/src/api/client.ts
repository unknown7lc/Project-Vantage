import type {
  HealthResponse,
  SystemStatusResponse,
  PortfolioSummary,
  Position,
  ConfigEntry,
  Order,
  ClosedPosition,
  RiskMetricsResponse,
  NewsItem,
  DecisionJournalEntry,
  EarningsEvent,
  BacktestSummary,
  BacktestDetail,
} from '../types/api';
import {
  mockHealth,
  mockSystemStatus,
  mockPortfolioSummary,
  mockPositions,
  mockConfig,
  mockOrders,
  mockClosedPositions,
  mockRiskMetrics,
  mockNews,
  mockDecisionJournal,
  mockEarnings,
  mockBacktestSummaries,
  mockBacktestDetails,
} from '../mocks/fixtures';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:3000';
const IS_MOCK = API_BASE.includes('localhost') || API_BASE === 'mock';

function loadFromStorage<T>(key: string, fallback: T): T {
  if (typeof window === 'undefined') return fallback;
  try {
    const raw = localStorage.getItem(`vantage_${key}`);
    if (raw) {
      let parsed = JSON.parse(raw);

      // Clean up identical duplicate headlines from repeated simulation clicks
      if (key === 'news' && Array.isArray(parsed)) {
        const seenHeadlines = new Set<string>();
        parsed = parsed.filter((item: Record<string, unknown>) => {
          const h = (item?.headline as string) || '';
          if (seenHeadlines.has(h)) return false;
          seenHeadlines.add(h);
          return true;
        });
      }

      // Auto-merge newly added seed items from fallback if they are missing
      if (Array.isArray(parsed) && Array.isArray(fallback) && fallback.length > 0) {
        const first = fallback[0];
        const idProp = typeof first === 'object' && first !== null && 'id' in first
          ? 'id'
          : typeof first === 'object' && first !== null && 'key' in first
          ? 'key'
          : null;

        if (idProp) {
          const parsedIds = new Set(parsed.map((item: Record<string, unknown>) => item?.[idProp]));
          const missing = (fallback as Record<string, unknown>[]).filter(
            (item) => !parsedIds.has(item?.[idProp])
          );
          if (missing.length > 0) {
            const merged = [...parsed, ...missing];
            saveToStorage(key, merged);
            return merged as T;
          }
        }
      }
      return parsed as T;
    }
  } catch (e) {
    console.warn(`[Storage] Failed to read ${key}:`, e);
  }
  return fallback;
}

function saveToStorage<T>(key: string, data: T): void {
  if (typeof window === 'undefined') return;
  try {
    localStorage.setItem(`vantage_${key}`, JSON.stringify(data));
  } catch (e) {
    console.warn(`[Storage] Failed to write ${key}:`, e);
  }
}

async function request<T>(endpoint: string, fallbackMock: T): Promise<T> {
  if (IS_MOCK) {
    // Artificial 100ms delay for realistic UI transition testing
    await new Promise((r) => setTimeout(r, 100));
    return fallbackMock;
  }

  try {
    const res = await fetch(`${API_BASE}${endpoint}`, {
      headers: { 'Accept': 'application/json' },
    });
    if (!res.ok) {
      console.warn(`[API] ${endpoint} returned ${res.status}. Falling back to mock data.`);
      return fallbackMock;
    }
    return (await res.json()) as T;
  } catch (err) {
    console.warn(`[API] Failed to fetch ${endpoint}. Falling back to mock data.`, err);
    return fallbackMock;
  }
}

export const api = {
  getHealth: () => request<HealthResponse>('/api/v1/health', mockHealth),
  getSystemStatus: () => request<SystemStatusResponse>('/api/v1/system/status', mockSystemStatus),
  getPortfolioSummary: () => request<PortfolioSummary>('/api/v1/portfolio/summary', mockPortfolioSummary),
  getPositions: () => request<Position[]>('/api/v1/positions', loadFromStorage('positions', mockPositions)),
  savePositions: (data: Position[]) => {
    saveToStorage('positions', data);
    return Promise.resolve(data);
  },
  getOrders: () => request<Order[]>('/api/v1/orders', loadFromStorage('orders', mockOrders)),
  saveOrders: (data: Order[]) => {
    saveToStorage('orders', data);
    return Promise.resolve(data);
  },
  getTradeHistory: () => request<ClosedPosition[]>('/api/v1/trades/history', loadFromStorage('trade_history', mockClosedPositions)),
  saveTradeHistory: (data: ClosedPosition[]) => {
    saveToStorage('trade_history', data);
    return Promise.resolve(data);
  },
  getConfig: () => request<ConfigEntry[]>('/api/v1/config', loadFromStorage('config', mockConfig)),
  saveConfig: (data: ConfigEntry[]) => {
    saveToStorage('config', data);
    return Promise.resolve(data);
  },
  getRiskMetrics: () => request<RiskMetricsResponse>('/api/v1/risk/metrics', loadFromStorage('risk_metrics', mockRiskMetrics)),
  saveRiskMetrics: (data: RiskMetricsResponse) => {
    saveToStorage('risk_metrics', data);
    return Promise.resolve(data);
  },
  getNews: () => request<NewsItem[]>('/api/v1/news', loadFromStorage('news', mockNews)),
  saveNews: (data: NewsItem[]) => {
    saveToStorage('news', data);
    return Promise.resolve(data);
  },
  getDecisionJournal: () => request<DecisionJournalEntry[]>('/api/v1/journal/decisions', loadFromStorage('decision_journal', mockDecisionJournal)),
  saveDecisionJournal: (data: DecisionJournalEntry[]) => {
    saveToStorage('decision_journal', data);
    return Promise.resolve(data);
  },
  getEarningsCalendar: () => request<EarningsEvent[]>('/api/v1/earnings/calendar', loadFromStorage('earnings', mockEarnings)),
  saveEarningsCalendar: (data: EarningsEvent[]) => {
    saveToStorage('earnings', data);
    return Promise.resolve(data);
  },
  getEarningsBlackouts: () => request<EarningsEvent[]>('/api/v1/earnings/blackouts', loadFromStorage('earnings', mockEarnings).filter(e => e.blackout_active)),
  getBacktestRuns: () => request<BacktestSummary[]>('/api/v1/backtest/runs', loadFromStorage('backtest_runs', mockBacktestSummaries)),
  saveBacktestRuns: (data: BacktestSummary[]) => {
    saveToStorage('backtest_runs', data);
    return Promise.resolve(data);
  },
  getBacktestDetail: (id: string) => {
    const defaultDetail = mockBacktestDetails[id] || mockBacktestDetails.bt_2y_production_v1;
    return request<BacktestDetail>(`/api/v1/backtest/runs/${id}`, loadFromStorage(`backtest_detail_${id}`, defaultDetail));
  },
  saveBacktestDetail: (id: string, data: BacktestDetail) => {
    saveToStorage(`backtest_detail_${id}`, data);
    return Promise.resolve(data);
  },
  resetDemoData: () => {
    if (typeof window !== 'undefined') {
      localStorage.removeItem('vantage_positions');
      localStorage.removeItem('vantage_orders');
      localStorage.removeItem('vantage_trade_history');
      localStorage.removeItem('vantage_config');
      localStorage.removeItem('vantage_risk_metrics');
      localStorage.removeItem('vantage_news');
      localStorage.removeItem('vantage_decision_journal');
      localStorage.removeItem('vantage_earnings');
      localStorage.removeItem('vantage_backtest_runs');
    }
  },
};

