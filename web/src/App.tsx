import { Suspense, lazy, useEffect, useState } from 'react';
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query';
import { api } from './api/client';
import { setupScrollReveal } from './utils/scrollReveal';
import { useVantageStream } from './api/stream';
import { useTerminalShortcuts } from './hooks/useTerminalShortcuts';
import { ShortcutsModal } from './components/common/ShortcutsModal';
import type { Position, Order, ClosedPosition, ConfigEntry, RiskMetricsResponse, NewsItem, DecisionJournalEntry, EarningsEvent, BacktestSummary, BacktestDetail, LiveArmRequest } from './types/api';
import { AppHeader } from './components/layout/AppHeader';
import { SidebarNav, type TabId } from './components/layout/SidebarNav';
import { SegmentedWorkspace } from './components/layout/SegmentedWorkspace';
import { OverviewView } from './views/OverviewView';
import { WatchlistPane } from './components/watchlist/WatchlistPane';
import { DockableLedger } from './components/layout/DockableLedger';
import './App.css';

const PositionsView = lazy(() => import('./views/PositionsView').then((m) => ({ default: m.PositionsView })));
const RiskView = lazy(() => import('./views/RiskView').then((m) => ({ default: m.RiskView })));
const JournalView = lazy(() => import('./views/JournalView').then((m) => ({ default: m.JournalView })));
const NewsView = lazy(() => import('./views/NewsView').then((m) => ({ default: m.NewsView })));
const ChartsView = lazy(() => import('./views/ChartsView').then((m) => ({ default: m.ChartsView })));
const StrategiesView = lazy(() => import('./views/StrategiesView').then((m) => ({ default: m.StrategiesView })));
const EarningsView = lazy(() => import('./views/EarningsView').then((m) => ({ default: m.EarningsView })));
const BacktestView = lazy(() => import('./views/BacktestView').then((m) => ({ default: m.BacktestView })));
const GatewayView = lazy(() => import('./views/GatewayView').then((m) => ({ default: m.GatewayView })));

const queryClient = new QueryClient();

export function VantageShell() {
  const [activeTab, setActiveTab] = useState<TabId>('overview');
  const [intelSubTab, setIntelSubTab] = useState<'news' | 'earnings' | 'journal'>('news');
  const [systemSubTab, setSystemSubTab] = useState<'risk' | 'strategies' | 'gateway'>('risk');
  const [isShortcutsOpen, setIsShortcutsOpen] = useState<boolean>(false);
  const [isMobileNavOpen, setIsMobileNavOpen] = useState<boolean>(false);
  const [theme, setTheme] = useState<'dark' | 'light'>(() => {
    try {
      const saved = localStorage.getItem('vantage_theme');
      if (saved === 'light' || saved === 'dark') return saved;
    } catch {
      // Ignore storage errors
    }
    return 'dark';
  });

  useEffect(() => {
    if (theme === 'light') {
      document.documentElement.dataset.theme = 'light';
    } else {
      delete document.documentElement.dataset.theme;
    }
    try {
      localStorage.setItem('vantage_theme', theme);
    } catch {
      // Ignore storage errors
    }
  }, [theme]);
  const [selectedSymbol, setSelectedSymbol] = useState<string>('RELIANCE');
  const [isWatchlistOpen, setIsWatchlistOpen] = useState<boolean>(() =>
    typeof window !== 'undefined' ? window.innerWidth > 900 : true
  );
  const qc = useQueryClient();
  const stream = useVantageStream();

  useTerminalShortcuts({
    onTabChange: setActiveTab,
    onToggleHelp: () => setIsShortcutsOpen((prev) => !prev),
    onEscape: () => setIsShortcutsOpen(false),
  });

  useEffect(() => {
    let cleanupRef: (() => void) | undefined;
    const raf = requestAnimationFrame(() => {
      cleanupRef = setupScrollReveal();
    });
    return () => {
      cancelAnimationFrame(raf);
      cleanupRef?.();
    };
  }, [activeTab, intelSubTab, systemSubTab]);

  const { data: health } = useQuery({
    queryKey: ['health'],
    queryFn: api.getHealth,
    refetchInterval: 5000,
  });

  const { data: systemStatus } = useQuery({
    queryKey: ['systemStatus'],
    queryFn: api.getSystemStatus,
    refetchInterval: 5000,
  });

  const { data: portfolio } = useQuery({
    queryKey: ['portfolio'],
    queryFn: api.getPortfolioSummary,
    refetchInterval: 5000,
  });

  const { data: positions } = useQuery({
    queryKey: ['positions'],
    queryFn: api.getPositions,
    refetchInterval: 5000,
  });

  const { data: orders } = useQuery({
    queryKey: ['orders'],
    queryFn: api.getOrders,
    refetchInterval: 5000,
  });

  const { data: tradeHistory } = useQuery({
    queryKey: ['tradeHistory'],
    queryFn: api.getTradeHistory,
    refetchInterval: 10000,
  });

  const { data: configList } = useQuery({
    queryKey: ['configList'],
    queryFn: api.getConfig,
  });

  const { data: riskMetrics } = useQuery({
    queryKey: ['riskMetrics'],
    queryFn: api.getRiskMetrics,
    refetchInterval: 5000,
  });

  const { data: newsList } = useQuery({
    queryKey: ['news'],
    queryFn: api.getNews,
    refetchInterval: 10000,
  });

  const { data: decisionsList } = useQuery({
    queryKey: ['decisionJournal'],
    queryFn: api.getDecisionJournal,
    refetchInterval: 10000,
  });

  const { data: earningsList } = useQuery({
    queryKey: ['earnings'],
    queryFn: api.getEarningsCalendar,
    refetchInterval: 10000,
  });

  const [activeBacktestId, setActiveBacktestId] = useState<string>('bt_2y_production_v1');

  const { data: backtestRuns } = useQuery({
    queryKey: ['backtestRuns'],
    queryFn: api.getBacktestRuns,
  });

  const { data: backtestDetail } = useQuery({
    queryKey: ['backtestDetail', activeBacktestId],
    queryFn: () => api.getBacktestDetail(activeBacktestId),
  });

  const { data: gatewayStatus } = useQuery({
    queryKey: ['gatewayStatus'],
    queryFn: api.getGatewayStatus,
    refetchInterval: 5000,
  });

  const { data: liveGates } = useQuery({
    queryKey: ['liveGates'],
    queryFn: api.getLiveGates,
  });

  const { data: reconciliation } = useQuery({
    queryKey: ['reconciliation'],
    queryFn: api.getReconciliation,
    refetchInterval: 10000,
  });

  const handleArmGateway = async (req: LiveArmRequest) => {
    const res = await api.armLiveGateway(req);
    qc.invalidateQueries({ queryKey: ['gatewayStatus'] });
    return res;
  };

  const handleDisarmGateway = async () => {
    const res = await api.disarmLiveGateway();
    qc.invalidateQueries({ queryKey: ['gatewayStatus'] });
    return res;
  };

  const handleRequestDailyToken = async () => {
    const res = await api.requestDailyToken();
    qc.invalidateQueries({ queryKey: ['gatewayStatus'] });
    return res;
  };

  const handleVerifyDailyToken = async (otp: string) => {
    const res = await api.verifyDailyToken(otp);
    qc.invalidateQueries({ queryKey: ['gatewayStatus'] });
    return res;
  };

  const handleTriggerReconcile = async () => {
    const res = await api.triggerReconcile();
    qc.invalidateQueries({ queryKey: ['reconciliation'] });
    return res;
  };

  const handleSaveNewRun = (summary: BacktestSummary, detail: BacktestDetail) => {
    const updated = [summary, ...(backtestRuns || [])];
    qc.setQueryData(['backtestRuns'], updated);
    qc.setQueryData(['backtestDetail', summary.id], detail);
    api.saveBacktestRuns(updated);
    api.saveBacktestDetail(summary.id, detail);
    setActiveBacktestId(summary.id);
  };

  const handleKillSwitch = () => {
    alert('HALT TRIGGERED: Telegram /kill dispatched. Halting bot ticks and closing open orders.');
  };

  const handleUpdatePositions = (newPositions: Position[]) => {
    qc.setQueryData(['positions'], newPositions);
    api.savePositions(newPositions);
  };

  const handleUpdateOrders = (newOrders: Order[]) => {
    qc.setQueryData(['orders'], newOrders);
    api.saveOrders(newOrders);
  };

  const handleUpdateTradeHistory = (newHistory: ClosedPosition[]) => {
    qc.setQueryData(['tradeHistory'], newHistory);
    api.saveTradeHistory(newHistory);
  };

  const handleUpdateConfig = (newConfig: ConfigEntry[]) => {
    qc.setQueryData(['configList'], newConfig);
    api.saveConfig(newConfig);
  };

  const handleUpdateRiskMetrics = (newMetrics: RiskMetricsResponse) => {
    qc.setQueryData(['riskMetrics'], newMetrics);
    api.saveRiskMetrics(newMetrics);
  };

  const handleUpdateNews = (newNews: NewsItem[]) => {
    qc.setQueryData(['news'], newNews);
    api.saveNews(newNews);
  };

  const handleUpdateDecisions = (newDecisions: DecisionJournalEntry[]) => {
    qc.setQueryData(['decisionJournal'], newDecisions);
    api.saveDecisionJournal(newDecisions);
  };

  const handleUpdateEarnings = (newEarnings: EarningsEvent[]) => {
    qc.setQueryData(['earnings'], newEarnings);
    api.saveEarningsCalendar(newEarnings);
  };

  const activeBlackoutsCount = earningsList?.filter((e) => e.blackout_active).length ?? 0;

  const handleFlattenAll = () => {
    if (!positions || positions.length === 0) return;
    const now = new Date().toISOString();
    const newlyClosed: ClosedPosition[] = positions.map((p) => ({
      id: `trade_${Date.now()}_${p.symbol.toLowerCase()}`,
      symbol: p.symbol,
      side: p.side,
      quantity: p.quantity,
      entry_price: p.entry_price,
      exit_price: p.current_price,
      realized_pnl_paise: p.unrealized_pnl_paise,
      realized_pnl_pct: p.unrealized_pnl_pct,
      strategy: p.strategy,
      opened_at: p.opened_at,
      closed_at: now,
      exit_reason: 'MANUAL_SQUAREOFF',
      r_multiple: p.unrealized_pnl_paise >= 0 ? 1.0 : -1.0,
    }));

    const updatedHistory = [...newlyClosed, ...(tradeHistory ?? [])];
    handleUpdatePositions([]);
    handleUpdateTradeHistory(updatedHistory);
  };

  const handleSquareOffSingle = (posId: string) => {
    const p = positions?.find((item) => item.id === posId);
    if (!p) return;
    const now = new Date().toISOString();
    const closed: ClosedPosition = {
      id: `trade_${Date.now()}_${p.symbol.toLowerCase()}`,
      symbol: p.symbol,
      side: p.side,
      quantity: p.quantity,
      entry_price: p.entry_price,
      exit_price: p.current_price,
      realized_pnl_paise: p.unrealized_pnl_paise,
      realized_pnl_pct: p.unrealized_pnl_pct,
      strategy: p.strategy,
      opened_at: p.opened_at,
      closed_at: now,
      exit_reason: 'MANUAL_SQUAREOFF',
      r_multiple: p.unrealized_pnl_paise >= 0 ? 1.0 : -1.0,
    };
    const updatedHistory = [closed, ...(tradeHistory ?? [])];
    const updatedPositions = positions?.filter((item) => item.id !== posId) ?? [];
    handleUpdatePositions(updatedPositions);
    handleUpdateTradeHistory(updatedHistory);
  };

  const handleResetDemo = () => {
    if (window.confirm('Reset demo portfolio, orders, and configuration back to initial default state?')) {
      api.resetDemoData();
      qc.invalidateQueries();
      window.location.reload();
    }
  };

  const currentHealth = riskMetrics?.halt_triggered && health
    ? { ...health, status: 'halted' as const }
    : health;

  return (
    <div className="app-container">
      {/* Dense Institutional Header with Real-Time SSE Heartbeat */}
      <AppHeader
        health={currentHealth}
        systemStatus={systemStatus}
        onKillSwitch={handleKillSwitch}
        onToggleWatchlist={() => setIsWatchlistOpen((prev) => !prev)}
        onToggleMobileNav={() => setIsMobileNavOpen((prev) => !prev)}
        isMobileNavOpen={isMobileNavOpen}
        theme={theme}
        onToggleTheme={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
        connectionStatus={stream.connectionStatus}
        lastPulse={stream.lastPulse}
        tickLatencyMs={stream.tickLatencyMs}
      />

      {/* Institutional Split-Pane Workstation */}
      <div className="v-workstation-body">
        <SidebarNav
          activeTab={activeTab}
          onTabChange={setActiveTab}
          openPositionsCount={positions?.length ?? 0}
          activeBlackoutsCount={activeBlackoutsCount}
          isLiveArmed={gatewayStatus?.mode === 'LIVE_ARMED'}
          equityPaise={portfolio?.total_equity_paise}
          dayPnlPaise={portfolio?.day_pnl_paise}
          dayPnlPct={portfolio?.day_pnl_pct}
          isMobileOpen={isMobileNavOpen}
          onCloseMobile={() => setIsMobileNavOpen(false)}
          onOpenShortcuts={() => setIsShortcutsOpen(true)}
        />

        <WatchlistPane
          selectedSymbol={selectedSymbol}
          onSelectSymbol={(sym) => {
            setSelectedSymbol(sym);
            setActiveTab('charts');
          }}
          positions={positions}
          isOpen={isWatchlistOpen}
          onToggle={() => setIsWatchlistOpen(!isWatchlistOpen)}
        />

        {/* Main Content Body */}
        <main className="main-content">
        <Suspense fallback={<div className="v-view-loading">Loading workspace…</div>}>
        {activeTab === 'overview' && (
          <OverviewView
            portfolio={portfolio}
            systemStatus={systemStatus}
            positions={positions}
            onNavigateToPositions={() => setActiveTab('positions')}
            connectionStatus={stream.connectionStatus}
            lastPulse={stream.lastPulse}
            tickLatencyMs={stream.tickLatencyMs}
            activities={stream.activities}
            triggerManualTick={stream.triggerManualTick}
            onSquareOffPosition={handleSquareOffSingle}
            onFlattenAll={handleFlattenAll}
          />
        )}

        {activeTab === 'positions' && (
          <PositionsView
            positions={positions}
            orders={orders}
            tradeHistory={tradeHistory}
            portfolio={portfolio}
            onUpdatePositions={handleUpdatePositions}
            onUpdateOrders={handleUpdateOrders}
            onUpdateTradeHistory={handleUpdateTradeHistory}
            onFlattenAll={handleFlattenAll}
          />
        )}

        {activeTab === 'charts' && <ChartsView />}

        {activeTab === 'intel' && (
          <SegmentedWorkspace
            title="Research & Intel"
            activeSegment={intelSubTab}
            onSegmentChange={setIntelSubTab}
            segments={[
              { id: 'news', label: 'News Feed' },
              {
                id: 'earnings',
                label: 'Earnings',
                badge: activeBlackoutsCount > 0 ? activeBlackoutsCount : undefined,
              },
              { id: 'journal', label: 'Decision Journal' },
            ]}
          >
            {intelSubTab === 'news' && (
              <NewsView news={newsList} onUpdateNews={handleUpdateNews} />
            )}
            {intelSubTab === 'earnings' && (
              <EarningsView earnings={earningsList} onUpdateEarnings={handleUpdateEarnings} />
            )}
            {intelSubTab === 'journal' && (
              <JournalView decisions={decisionsList} onUpdateDecisions={handleUpdateDecisions} />
            )}
          </SegmentedWorkspace>
        )}

        {activeTab === 'backtest' && (
          <BacktestView
            runs={backtestRuns}
            activeRunDetail={backtestDetail}
            onSelectRun={setActiveBacktestId}
            onSaveNewRun={handleSaveNewRun}
          />
        )}

        {activeTab === 'system' && (
          <SegmentedWorkspace
            title="System & Risk"
            activeSegment={systemSubTab}
            onSegmentChange={setSystemSubTab}
            segments={[
              { id: 'risk', label: 'Risk Console' },
              { id: 'strategies', label: 'Strategies' },
              {
                id: 'gateway',
                label: 'Live Gateway',
                badge: gatewayStatus?.mode === 'LIVE_ARMED' ? 'LIVE' : undefined,
                badgeVariant: 'live',
              },
            ]}
          >
            {systemSubTab === 'risk' && (
              <RiskView
                riskMetrics={riskMetrics}
                onUpdateRiskMetrics={handleUpdateRiskMetrics}
                portfolio={portfolio}
              />
            )}
            {systemSubTab === 'strategies' && (
              <StrategiesView configList={configList} onUpdateConfig={handleUpdateConfig} />
            )}
            {systemSubTab === 'gateway' && (
              <GatewayView
                status={gatewayStatus}
                gates={liveGates}
                reconciliation={reconciliation}
                onArmGateway={handleArmGateway}
                onDisarmGateway={handleDisarmGateway}
                onRequestDailyToken={handleRequestDailyToken}
                onVerifyDailyToken={handleVerifyDailyToken}
                onTriggerReconcile={handleTriggerReconcile}
              />
            )}
          </SegmentedWorkspace>
        )}
        </Suspense>
      </main>
    </div>

    {/* Dockable Bottom Ledger Across All Views */}
    <DockableLedger
      positions={positions}
      orders={orders}
      reconciliation={reconciliation}
      onSquareOff={handleSquareOffSingle}
      onFlattenAll={() => {
        if (window.confirm('EMERGENCY FLATTEN: Square off all open positions immediately?')) {
          handleFlattenAll();
        }
      }}
      onSelectSymbol={(sym) => {
        setSelectedSymbol(sym);
        setActiveTab('charts');
      }}
    />

      {/* Terminal Footer */}
      <footer className="app-footer">
        <div>Project Vantage · Clean-sheet NSE paper trading bot</div>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
          <button
            type="button"
            onClick={() => setIsShortcutsOpen(true)}
            style={{
              background: 'transparent',
              border: '1px solid var(--border-subtle)',
              color: 'var(--text-secondary)',
              fontSize: '10px',
              fontFamily: 'var(--font-mono)',
              padding: '2px 7px',
              borderRadius: 'var(--radius-xs)',
              cursor: 'pointer',
            }}
            title="Press ? or h anytime"
          >
            [ ? ] Hotkeys
          </button>
          <button
            type="button"
            onClick={handleResetDemo}
            style={{
              background: 'transparent',
              border: 'none',
              color: 'var(--text-muted)',
              fontSize: '10px',
              fontFamily: 'var(--font-mono)',
              cursor: 'pointer',
              textDecoration: 'underline',
            }}
          >
            Reset Demo State
          </button>
          <span className="tnum">Live Gateway &amp; Institutional Risk Gates · Cloudflare Pages</span>
        </div>
      </footer>

      {/* Keyboard Shortcuts Cheat Sheet Modal */}
      <ShortcutsModal
        isOpen={isShortcutsOpen}
        onClose={() => setIsShortcutsOpen(false)}
      />
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <VantageShell />
    </QueryClientProvider>
  );
}
