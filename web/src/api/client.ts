import type { HealthResponse, SystemStatusResponse, PortfolioSummary, Position, ConfigEntry, Order, ClosedPosition } from '../types/api';
import { mockHealth, mockSystemStatus, mockPortfolioSummary, mockPositions, mockConfig, mockOrders, mockClosedPositions } from '../mocks/fixtures';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:3000';
const IS_MOCK = API_BASE.includes('localhost') || API_BASE === 'mock';

async function request<T>(endpoint: string, fallbackMock: T): Promise<T> {
  if (IS_MOCK) {
    // Artificial 150ms delay for realistic UI transition testing
    await new Promise((r) => setTimeout(r, 150));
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
  getPositions: () => request<Position[]>('/api/v1/positions', mockPositions),
  getOrders: () => request<Order[]>('/api/v1/orders', mockOrders),
  getTradeHistory: () => request<ClosedPosition[]>('/api/v1/trades/history', mockClosedPositions),
  getConfig: () => request<ConfigEntry[]>('/api/v1/config', mockConfig),
};

