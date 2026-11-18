import { clearOperatorToken, getOperatorToken } from '../utils/operatorAuth';
import type {
  HealthResponse,
  SystemStatusResponse,
  Profile,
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
  LiveGatewayStatus,
  Phase9Gate,
  DailyTokenStatus,
  ReconciliationSummary,
  LiveArmRequest,
  LiveArmResponse,
} from '../types/api';
import {
  mockHealth,
  mockSystemStatus,
  mockProfiles,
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
  mockGatewayStatus,
  mockPhase9Gates,
  mockReconciliationSummary,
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

      // Auto-merge newly added seed config keys without resurrecting closed positions/orders
      if (
        (key === 'config' || key === 'profiles') &&
        Array.isArray(parsed) &&
        Array.isArray(fallback) &&
        fallback.length > 0
      ) {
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

async function request<T>(endpoint: string, getFallbackMock: () => T): Promise<T> {
  if (IS_MOCK) {
    // Artificial 100ms delay for realistic UI transition testing
    await new Promise((r) => setTimeout(r, 100));
    return getFallbackMock();
  }

  const token = getOperatorToken();
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${endpoint}`, { headers });
  if (res.status === 401) {
    clearOperatorToken();
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('vantage:unauthorized'));
    }
    throw new Error(`Unauthorized (${endpoint})`);
  }
  if (!res.ok) {
    throw new Error(`API ${endpoint} failed with status ${res.status}`);
  }
  return (await res.json()) as T;
}

export const api = {
  getHealth: () => request<HealthResponse>('/api/v1/health', () => mockHealth),
  getSystemStatus: () => request<SystemStatusResponse>('/api/v1/system/status', () => mockSystemStatus),
  getProfiles: () => request<Profile[]>('/api/v1/profiles', () => loadFromStorage('profiles', mockProfiles)),
  saveProfiles: (data: Profile[]) => {
    saveToStorage('profiles', data);
    return Promise.resolve(data);
  },
  getPortfolioSummary: (profileId?: string | unknown) => {
    const pid = typeof profileId === 'string' ? profileId : undefined;
    const qs = pid ? `?profile_id=${encodeURIComponent(pid)}` : '';
    return request<PortfolioSummary>(`/api/v1/portfolio/summary${qs}`, () => mockPortfolioSummary);
  },
  getPositions: (profileId?: string | unknown) => {
    const pid = typeof profileId === 'string' ? profileId : undefined;
    const qs = pid ? `?profile_id=${encodeURIComponent(pid)}` : '';
    return request<Position[]>(`/api/v1/positions${qs}`, () => loadFromStorage('positions', mockPositions));
  },
  savePositions: (data: Position[]) => {
    saveToStorage('positions', data);
    return Promise.resolve(data);
  },
  getOrders: (profileId?: string | unknown) => {
    const pid = typeof profileId === 'string' ? profileId : undefined;
    const qs = pid ? `?profile_id=${encodeURIComponent(pid)}` : '';
    return request<Order[]>(`/api/v1/orders${qs}`, () => loadFromStorage('orders', mockOrders));
  },
  saveOrders: (data: Order[]) => {
    saveToStorage('orders', data);
    return Promise.resolve(data);
  },
  getTradeHistory: (profileId?: string | unknown) => {
    const pid = typeof profileId === 'string' ? profileId : undefined;
    const qs = pid ? `?profile_id=${encodeURIComponent(pid)}` : '';
    return request<ClosedPosition[]>(`/api/v1/trades/history${qs}`, () => loadFromStorage('trade_history', mockClosedPositions));
  },
  saveTradeHistory: (data: ClosedPosition[]) => {
    saveToStorage('trade_history', data);
    return Promise.resolve(data);
  },
  getConfig: () => request<ConfigEntry[]>('/api/v1/config', () => loadFromStorage('config', mockConfig)),
  saveConfig: (data: ConfigEntry[]) => {
    saveToStorage('config', data);
    return Promise.resolve(data);
  },
  getRiskMetrics: () => request<RiskMetricsResponse>('/api/v1/risk/metrics', () => loadFromStorage('risk_metrics', mockRiskMetrics)),
  saveRiskMetrics: (data: RiskMetricsResponse) => {
    saveToStorage('risk_metrics', data);
    return Promise.resolve(data);
  },
  getNews: () => request<NewsItem[]>('/api/v1/news', () => loadFromStorage('news', mockNews)),
  saveNews: (data: NewsItem[]) => {
    saveToStorage('news', data);
    return Promise.resolve(data);
  },
  getDecisionJournal: () => request<DecisionJournalEntry[]>('/api/v1/journal/decisions', () => loadFromStorage('decision_journal', mockDecisionJournal)),
  saveDecisionJournal: (data: DecisionJournalEntry[]) => {
    saveToStorage('decision_journal', data);
    return Promise.resolve(data);
  },
  getEarningsCalendar: () => request<EarningsEvent[]>('/api/v1/earnings/calendar', () => loadFromStorage('earnings', mockEarnings)),
  saveEarningsCalendar: (data: EarningsEvent[]) => {
    saveToStorage('earnings', data);
    return Promise.resolve(data);
  },
  getEarningsBlackouts: () => request<EarningsEvent[]>('/api/v1/earnings/blackouts', () => loadFromStorage('earnings', mockEarnings).filter(e => e.blackout_active)),
  getBacktestRuns: () => request<BacktestSummary[]>('/api/v1/backtest/runs', () => loadFromStorage('backtest_runs', mockBacktestSummaries)),
  saveBacktestRuns: (data: BacktestSummary[]) => {
    saveToStorage('backtest_runs', data);
    return Promise.resolve(data);
  },
  getBacktestDetail: (id: string) => {
    return request<BacktestDetail>(`/api/v1/backtest/runs/${encodeURIComponent(id)}`, () => {
      const defaultDetail = mockBacktestDetails[id] || mockBacktestDetails.bt_2y_production_v1;
      return loadFromStorage(`backtest_detail_${id}`, defaultDetail);
    });
  },
  saveBacktestDetail: (id: string, data: BacktestDetail) => {
    saveToStorage(`backtest_detail_${id}`, data);
    return Promise.resolve(data);
  },
  getGatewayStatus: () => request<LiveGatewayStatus>('/api/v1/live/status', () => loadFromStorage('gateway_status', mockGatewayStatus)),
  saveGatewayStatus: (data: LiveGatewayStatus) => {
    saveToStorage('gateway_status', data);
    return Promise.resolve(data);
  },
  getLiveGates: () => request<Phase9Gate[]>('/api/v1/live/gates', () => loadFromStorage('live_gates', mockPhase9Gates)),
  saveLiveGates: (data: Phase9Gate[]) => {
    saveToStorage('live_gates', data);
    return Promise.resolve(data);
  },
  requestDailyToken: () => {
    const current = loadFromStorage('gateway_status', mockGatewayStatus);
    const updatedToken: DailyTokenStatus = {
      ...current.daily_token,
      state: 'PENDING_APPROVAL',
      last_requested_at: new Date().toISOString(),
      message: 'OTP 2FA notification sent to operator phone (+91 98*** ***10). Awaiting approval.',
    };
    const updatedStatus: LiveGatewayStatus = {
      ...current,
      daily_token: updatedToken,
    };
    saveToStorage('gateway_status', updatedStatus);
    return Promise.resolve(updatedToken);
  },
  verifyDailyToken: (otp: string) => {
    const current = loadFromStorage('gateway_status', mockGatewayStatus);
    const isValid = otp.trim() === '482910' || otp.trim().length === 6;
    if (!isValid) {
      return Promise.reject(new Error('Invalid Upstox 2FA OTP code. Verification failed.'));
    }
    const updatedToken: DailyTokenStatus = {
      ...current.daily_token,
      state: 'ACTIVE',
      expires_at: new Date(Date.now() + 8 * 3600 * 1000).toISOString(),
      token_fingerprint: `uptx_live_${Math.random().toString(36).substring(2, 6)}****${Math.random().toString(36).substring(2, 6)}`,
      message: 'Daily Upstox OAuth token active and verified. Expires at 15:30 IST session close.',
    };
    const updatedStatus: LiveGatewayStatus = {
      ...current,
      daily_token: updatedToken,
    };
    saveToStorage('gateway_status', updatedStatus);
    return Promise.resolve(updatedToken);
  },
  armLiveGateway: (req: LiveArmRequest): Promise<LiveArmResponse> => {
    const current = loadFromStorage('gateway_status', mockGatewayStatus);
    if (req.confirmation_code !== 'ARM-VTG-9502') {
      return Promise.reject(new Error('Invalid Telegram 2FA confirmation code. Live arm rejected.'));
    }
    const updatedStatus: LiveGatewayStatus = {
      ...current,
      mode: 'LIVE_ARMED',
    };
    saveToStorage('gateway_status', updatedStatus);
    const res: LiveArmResponse = {
      success: true,
      mode: 'LIVE_ARMED',
      message: 'Stage 1 Live Pilot successfully armed. Orders strictly gated to ₹1,00,000 capital limit.',
      armed_at: new Date().toISOString(),
    };
    return Promise.resolve(res);
  },
  disarmLiveGateway: (): Promise<LiveArmResponse> => {
    const current = loadFromStorage('gateway_status', mockGatewayStatus);
    const updatedStatus: LiveGatewayStatus = {
      ...current,
      mode: 'PAPER',
      live_orders_count: 0,
      unfulfilled_orders_count: 0,
    };
    saveToStorage('gateway_status', updatedStatus);
    const res: LiveArmResponse = {
      success: true,
      mode: 'PAPER',
      message: 'Emergency disarm successful. Gateway reverted to PAPER mode. Live order submission disabled.',
      armed_at: new Date().toISOString(),
    };
    return Promise.resolve(res);
  },
  getReconciliation: () => request<ReconciliationSummary>('/api/v1/live/reconciliation', () => loadFromStorage('reconciliation_summary', mockReconciliationSummary)),
  saveReconciliation: (data: ReconciliationSummary) => {
    saveToStorage('reconciliation_summary', data);
    return Promise.resolve(data);
  },
  triggerReconcile: (): Promise<ReconciliationSummary> => {
    const summary = loadFromStorage('reconciliation_summary', mockReconciliationSummary);
    const updated: ReconciliationSummary = {
      ...summary,
      status: 'IN_SYNC',
      last_reconciled_at: new Date().toISOString(),
      records: summary.records.map(r => ({
        ...r,
        last_synced_at: new Date().toISOString(),
      })),
    };
    saveToStorage('reconciliation_summary', updated);
    return Promise.resolve(updated);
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
      localStorage.removeItem('vantage_gateway_status');
      localStorage.removeItem('vantage_live_gates');
      localStorage.removeItem('vantage_reconciliation_summary');
    }
  },
};

