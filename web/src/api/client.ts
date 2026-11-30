import { clearOperatorToken, getOperatorToken, verifyDemoPassphrase } from '../utils/operatorAuth';
import type {
  HealthResponse,
  SystemStatusResponse,
  Profile,
  UniverseSymbol,
  ChartCandlesResponse,
  PortfolioSummary,
  Position,
  ConfigEntry,
  ConfigUpdateRequest,
  ConfigUpdateResponse,
  AuditLogEntry,
  AuthVerifyResponse,
  Order,
  ClosedPosition,
  RiskMetricsResponse,
  NewsItem,
  DecisionJournalEntry,
  EarningsEvent,
  BacktestSummary,
  BacktestDetail,
  BacktestRunRequest,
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
  mockUniverse,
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
import { buildMockChartResponse, type ChartTimeframe } from '../mocks/candles';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:3000';
const IS_MOCK = API_BASE.includes('localhost') || API_BASE === 'mock';
const unavailableEndpoints = new Set<string>();

export class ApiHttpError extends Error {
  status: number;
  detail?: string;

  constructor(status: number, message: string, detail?: string) {
    super(message);
    this.name = 'ApiHttpError';
    this.status = status;
    this.detail = detail;
  }
}

async function extractErrorDetail(res: Response): Promise<string | undefined> {
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body?.detail === 'string') return body.detail;
  } catch {
    // Ignore non-JSON error body
  }
  return undefined;
}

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
    throw new ApiHttpError(401, `Unauthorized (${endpoint})`);
  }
  if (!res.ok) {
    const detail = await extractErrorDetail(res);
    throw new ApiHttpError(res.status, detail || `API ${endpoint} failed with status ${res.status}`, detail);
  }
  return (await res.json()) as T;
}

/**
 * Request an endpoint that may not yet be implemented on the live backend (returns 404).
 * In live mode, 404 returns `liveEmptyFallback` (never mock fixtures) so the UI stays clean
 * without throwing or burning retries/rate-limit budget.
 */
async function requestOptional<T>(
  endpoint: string,
  getFallbackMock: () => T,
  liveEmptyFallback: T
): Promise<T> {
  if (IS_MOCK) {
    await new Promise((r) => setTimeout(r, 100));
    return getFallbackMock();
  }

  const basePath = endpoint.split('?')[0];
  if (unavailableEndpoints.has(basePath)) {
    return liveEmptyFallback;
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
    throw new ApiHttpError(401, `Unauthorized (${endpoint})`);
  }
  if (res.status === 404) {
    const detail = await extractErrorDetail(res);
    if (!detail || detail === 'Not Found') {
      unavailableEndpoints.add(basePath);
    }
    return liveEmptyFallback;
  }
  if (!res.ok) {
    const detail = await extractErrorDetail(res);
    throw new ApiHttpError(res.status, detail || `API ${endpoint} failed with status ${res.status}`, detail);
  }
  return (await res.json()) as T;
}

function assertMockOnly(feature: string): void {
  if (!IS_MOCK) {
    throw new Error(`${feature} is disabled in live paper-trading mode until backend support is wired.`);
  }
}

export const api = {
  getHealth: () => request<HealthResponse>('/api/v1/health', () => mockHealth),
  getSystemStatus: () => request<SystemStatusResponse>('/api/v1/system/status', () => mockSystemStatus),
  getProfiles: () => request<Profile[]>('/api/v1/profiles', () => loadFromStorage('profiles', mockProfiles)),
  getUniverse: (profileId?: string | unknown) => {
    const pid = typeof profileId === 'string' ? profileId : undefined;
    const qs = pid ? `?profile_id=${encodeURIComponent(pid)}` : '';
    return requestOptional<UniverseSymbol[]>(
      `/api/v1/universe${qs}`,
      () => mockUniverse,
      []
    );
  },
  getChartCandles: (symbol: string, timeframe: ChartTimeframe = '5m', limit = 200) => {
    const sym = symbol.trim().toUpperCase();
    const qs = `?symbol=${encodeURIComponent(sym)}&timeframe=${encodeURIComponent(timeframe)}&limit=${limit}`;
    return requestOptional<ChartCandlesResponse | null>(
      `/api/v1/charts/candles${qs}`,
      () => {
        const entry = mockUniverse.find((u) => u.symbol === sym);
        const basePrice = entry?.ltp ? parseFloat(entry.ltp) : 1500;
        const mockSeries = buildMockChartResponse(sym, timeframe, basePrice);
        const ltpNum = parseFloat(mockSeries.ltp);
        return {
          symbol: sym,
          timeframe,
          source: 'mock',
          candles: mockSeries.candles.slice(-limit).map((c) => ({
            time: c.time,
            open: c.open.toFixed(2),
            high: c.high.toFixed(2),
            low: c.low.toFixed(2),
            close: c.close.toFixed(2),
            volume: c.volume,
          })),
          ltp: mockSeries.ltp,
          day_high: mockSeries.day_high,
          day_low: mockSeries.day_low,
          day_volume: mockSeries.day_volume,
          indicators: {
            ema_fast: (ltpNum * 0.997).toFixed(2),
            ema_slow: (ltpNum * 0.992).toFixed(2),
            rsi_14: 58.4,
            atr_14: (ltpNum * 0.0095).toFixed(2),
            vwap: (ltpNum * 0.996).toFixed(2),
            volume_avg: '38500',
            trend: 'BULLISH',
            warmed_up: true,
          },
        };
      },
      null
    );
  },
  saveProfiles: (data: Profile[]) => {
    assertMockOnly('Profile editing');
    saveToStorage('profiles', data);
    return Promise.resolve(data);
  },
  verifyOperatorToken: async (token: string): Promise<AuthVerifyResponse> => {
    if (IS_MOCK) {
      await new Promise((r) => setTimeout(r, 60));
      if (!verifyDemoPassphrase(token)) {
        throw new ApiHttpError(401, 'Invalid passphrase. Demo passphrase: vantage-admin');
      }
      return { ok: true, actor: 'mock:admin' };
    }

    const res = await fetch(`${API_BASE}/api/v1/auth/verify`, {
      method: 'POST',
      headers: {
        Accept: 'application/json',
        Authorization: `Bearer ${token}`,
      },
    });
    if (!res.ok) {
      const detail = await extractErrorDetail(res);
      throw new ApiHttpError(res.status, detail || `Auth verification failed (${res.status})`, detail);
    }
    return (await res.json()) as AuthVerifyResponse;
  },
  getPortfolioSummary: (profileId?: string | unknown) => {
    const pid = typeof profileId === 'string' ? profileId : undefined;
    const qs = pid ? `?profile_id=${encodeURIComponent(pid)}` : '';
    return requestOptional<PortfolioSummary | null>(
      `/api/v1/portfolio/summary${qs}`,
      () => mockPortfolioSummary,
      null
    );
  },
  getPositions: (profileId?: string | unknown) => {
    const pid = typeof profileId === 'string' ? profileId : undefined;
    const qs = pid ? `?profile_id=${encodeURIComponent(pid)}` : '';
    return requestOptional<Position[]>(
      `/api/v1/positions${qs}`,
      () => loadFromStorage('positions', mockPositions),
      []
    );
  },
  savePositions: (data: Position[]) => {
    assertMockOnly('Local position mutation');
    saveToStorage('positions', data);
    return Promise.resolve(data);
  },
  getOrders: (profileId?: string | unknown) => {
    const pid = typeof profileId === 'string' ? profileId : undefined;
    const qs = pid ? `?profile_id=${encodeURIComponent(pid)}` : '';
    return requestOptional<Order[]>(
      `/api/v1/orders${qs}`,
      () => loadFromStorage('orders', mockOrders),
      []
    );
  },
  saveOrders: (data: Order[]) => {
    assertMockOnly('Local order mutation');
    saveToStorage('orders', data);
    return Promise.resolve(data);
  },
  getTradeHistory: (profileId?: string | unknown) => {
    const pid = typeof profileId === 'string' ? profileId : undefined;
    const qs = pid ? `?profile_id=${encodeURIComponent(pid)}` : '';
    return requestOptional<ClosedPosition[]>(
      `/api/v1/trades/history${qs}`,
      () => loadFromStorage('trade_history', mockClosedPositions),
      []
    );
  },
  saveTradeHistory: (data: ClosedPosition[]) => {
    assertMockOnly('Local trade history mutation');
    saveToStorage('trade_history', data);
    return Promise.resolve(data);
  },
  getConfig: () => request<ConfigEntry[]>('/api/v1/config', () => loadFromStorage('config', mockConfig)),
  updateConfig: async (key: string, body: ConfigUpdateRequest): Promise<ConfigUpdateResponse> => {
    if (IS_MOCK) {
      await new Promise((r) => setTimeout(r, 80));
      const current = loadFromStorage<ConfigEntry[]>('config', mockConfig);
      const existing = current.find((item) => item.key === key);
      if (!existing) {
        throw new ApiHttpError(404, `Unknown config key: ${key}`);
      }
      if (existing.version !== body.expected_version) {
        throw new ApiHttpError(409, `Stale version for ${key}: expected ${existing.version}, got ${body.expected_version}`);
      }
      if (existing.level === 'sensitive') {
        return {
          status: 'PENDING_CONFIRMATION',
          entry: existing,
          change_request_id: `mock_${Date.now().toString(36)}`,
          expires_at: new Date(Date.now() + 10 * 60 * 1000).toISOString(),
        };
      }
      const updatedEntry: ConfigEntry = {
        ...existing,
        value: body.value,
        version: existing.version + 1,
      };
      saveToStorage(
        'config',
        current.map((item) => (item.key === key ? updatedEntry : item))
      );
      return { status: 'APPLIED', entry: updatedEntry };
    }

    const token = getOperatorToken();
    const headers: Record<string, string> = {
      Accept: 'application/json',
      'Content-Type': 'application/json',
    };
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }

    const res = await fetch(`${API_BASE}/api/v1/config/${encodeURIComponent(key)}`, {
      method: 'PUT',
      headers,
      body: JSON.stringify(body),
    });

    if (res.status === 401) {
      clearOperatorToken();
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('vantage:unauthorized'));
      }
      throw new ApiHttpError(401, 'Unauthorized: operator credentials expired or invalid.');
    }

    if (!res.ok) {
      const detail = await extractErrorDetail(res);
      throw new ApiHttpError(res.status, detail || `Config update failed (${res.status})`, detail);
    }

    return (await res.json()) as ConfigUpdateResponse;
  },
  getAudit: (limit = 100) =>
    request<AuditLogEntry[]>(`/api/v1/audit?limit=${limit}`, () => []),
  saveConfig: (data: ConfigEntry[]) => {
    assertMockOnly('Local config overwrite');
    saveToStorage('config', data);
    return Promise.resolve(data);
  },
  getRiskMetrics: () =>
    requestOptional<RiskMetricsResponse | null>(
      '/api/v1/risk/metrics',
      () => loadFromStorage('risk_metrics', mockRiskMetrics),
      null
    ),
  saveRiskMetrics: (data: RiskMetricsResponse) => {
    assertMockOnly('Risk drill mutation');
    saveToStorage('risk_metrics', data);
    return Promise.resolve(data);
  },
  getNews: () =>
    requestOptional<NewsItem[]>(
      '/api/v1/news',
      () => loadFromStorage('news', mockNews),
      []
    ),
  saveNews: (data: NewsItem[]) => {
    assertMockOnly('News simulation');
    saveToStorage('news', data);
    return Promise.resolve(data);
  },
  getDecisionJournal: () =>
    requestOptional<DecisionJournalEntry[]>(
      '/api/v1/journal/decisions',
      () => loadFromStorage('decision_journal', mockDecisionJournal),
      []
    ),
  saveDecisionJournal: (data: DecisionJournalEntry[]) => {
    assertMockOnly('Local decision journal mutation');
    saveToStorage('decision_journal', data);
    return Promise.resolve(data);
  },
  getEarningsCalendar: () =>
    requestOptional<EarningsEvent[]>(
      '/api/v1/earnings/calendar',
      () => loadFromStorage('earnings', mockEarnings),
      []
    ),
  saveEarningsCalendar: (data: EarningsEvent[]) => {
    assertMockOnly('Earnings simulation');
    saveToStorage('earnings', data);
    return Promise.resolve(data);
  },
  getEarningsBlackouts: () =>
    requestOptional<EarningsEvent[]>(
      '/api/v1/earnings/blackouts',
      () => loadFromStorage('earnings', mockEarnings).filter((e) => e.blackout_active),
      []
    ),
  getBacktestRuns: () =>
    requestOptional<BacktestSummary[]>(
      '/api/v1/backtest/runs',
      () => loadFromStorage('backtest_runs', mockBacktestSummaries),
      []
    ),
  saveBacktestRuns: (data: BacktestSummary[]) => {
    assertMockOnly('Backtest simulation');
    saveToStorage('backtest_runs', data);
    return Promise.resolve(data);
  },
  getBacktestDetail: (id: string) => {
    return requestOptional<BacktestDetail | null>(
      `/api/v1/backtest/runs/${encodeURIComponent(id)}`,
      () => {
        const defaultDetail = mockBacktestDetails[id] || mockBacktestDetails.bt_2y_production_v1;
        return loadFromStorage(`backtest_detail_${id}`, defaultDetail);
      },
      null
    );
  },
  saveBacktestDetail: (id: string, data: BacktestDetail) => {
    assertMockOnly('Backtest detail simulation');
    saveToStorage(`backtest_detail_${id}`, data);
    return Promise.resolve(data);
  },
  triggerBacktestRun: async (req: BacktestRunRequest): Promise<BacktestSummary> => {
    const token = getOperatorToken();
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      Accept: 'application/json',
    };
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
    const res = await fetch(`${API_BASE}/api/v1/backtest/runs`, {
      method: 'POST',
      headers,
      body: JSON.stringify(req),
    });
    if (res.status === 401) {
      clearOperatorToken();
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new CustomEvent('vantage:unauthorized'));
      }
      throw new ApiHttpError(401, 'Unauthorized (/api/v1/backtest/runs)');
    }
    if (!res.ok) {
      const detail = await extractErrorDetail(res);
      throw new ApiHttpError(res.status, detail || `HTTP ${res.status}`, detail);
    }
    return (await res.json()) as BacktestSummary;
  },
  getGatewayStatus: () =>
    requestOptional<LiveGatewayStatus | null>(
      '/api/v1/live/status',
      () => loadFromStorage('gateway_status', mockGatewayStatus),
      null
    ),
  saveGatewayStatus: (data: LiveGatewayStatus) => {
    assertMockOnly('Gateway status simulation');
    saveToStorage('gateway_status', data);
    return Promise.resolve(data);
  },
  getLiveGates: () =>
    requestOptional<Phase9Gate[]>(
      '/api/v1/live/gates',
      () => loadFromStorage('live_gates', mockPhase9Gates),
      []
    ),
  saveLiveGates: (data: Phase9Gate[]) => {
    assertMockOnly('Live gate simulation');
    saveToStorage('live_gates', data);
    return Promise.resolve(data);
  },
  requestDailyToken: () => {
    assertMockOnly('Daily token simulation');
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
    assertMockOnly('Daily token OTP verification');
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
    assertMockOnly('Live gateway arming');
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
    assertMockOnly('Live gateway disarming');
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
  getReconciliation: () =>
    requestOptional<ReconciliationSummary | null>(
      '/api/v1/live/reconciliation',
      () => loadFromStorage('reconciliation_summary', mockReconciliationSummary),
      null
    ),
  saveReconciliation: (data: ReconciliationSummary) => {
    assertMockOnly('Reconciliation simulation');
    saveToStorage('reconciliation_summary', data);
    return Promise.resolve(data);
  },
  triggerReconcile: (): Promise<ReconciliationSummary> => {
    assertMockOnly('Reconciliation trigger');
    const summary = loadFromStorage('reconciliation_summary', mockReconciliationSummary);
    const updated: ReconciliationSummary = {
      ...summary,
      status: 'IN_SYNC',
      last_reconciled_at: new Date().toISOString(),
      records: summary.records.map((r) => ({
        ...r,
        last_synced_at: new Date().toISOString(),
      })),
    };
    saveToStorage('reconciliation_summary', updated);
    return Promise.resolve(updated);
  },
  resetDemoData: () => {
    if (!IS_MOCK) return;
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
