import { Suspense, lazy, useCallback, useEffect, useMemo, useState } from 'react';
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiHttpError } from './api/client';
import { setupScrollReveal } from './utils/scrollReveal';
import { useVantageStream } from './api/stream';
import { useTerminalShortcuts } from './hooks/useTerminalShortcuts';
import { ShortcutsModal } from './components/common/ShortcutsModal';
import { CommandPalette, type CommandItem } from './components/common/CommandPalette';
import { ConfirmDialog } from './components/common/ConfirmDialog';
import { ToastStack, type ToastItem } from './components/common/ToastStack';
import { OperatorUnlockModal } from './components/common/OperatorUnlockModal';
import { clearOperatorToken, getOperatorToken, isMockApiMode, setOperatorToken } from './utils/operatorAuth';
import { isNseTickWindow } from './utils/session';
import type { Position, Order, ClosedPosition, ConfigUpdateResponse, RiskMetricsResponse, NewsItem, DecisionJournalEntry, EarningsEvent, BacktestSummary, BacktestDetail, LiveArmRequest, LiveArmResponse, PortfolioSummary } from './types/api';
import { AppHeader } from './components/layout/AppHeader';
import { SidebarNav, type TabId, type PaperProfileId } from './components/layout/SidebarNav';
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

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: false,
      refetchOnWindowFocus: false,
    },
  },
});

const stopOn404 = (ms: number) => (query: { state: { error: unknown } }) =>
  query.state.error && String(query.state.error).includes('404') ? false : ms;

const VALID_TABS: TabId[] = ['overview', 'positions', 'charts', 'intel', 'backtest', 'system'];
const VALID_INTEL = ['news', 'earnings', 'journal'] as const;
const VALID_SYSTEM = ['risk', 'strategies', 'gateway'] as const;

function parseRouteHash(): {
  tab: TabId;
  intel: 'news' | 'earnings' | 'journal';
  system: 'risk' | 'strategies' | 'gateway';
} {
  if (typeof window === 'undefined') {
    return { tab: 'overview', intel: 'news', system: 'risk' };
  }
  const raw = window.location.hash.replace(/^#\/?/, '');
  const [head, sub] = raw.split('/');
  const tab = VALID_TABS.includes(head as TabId) ? (head as TabId) : 'overview';
  const intel = (VALID_INTEL as readonly string[]).includes(sub)
    ? (sub as 'news' | 'earnings' | 'journal')
    : 'news';
  const system = (VALID_SYSTEM as readonly string[]).includes(sub)
    ? (sub as 'risk' | 'strategies' | 'gateway')
    : 'risk';
  return { tab, intel, system };
}

export function VantageShell() {
  const initialRoute = parseRouteHash();
  const [activeTab, setActiveTab] = useState<TabId>(initialRoute.tab);
  const [intelSubTab, setIntelSubTab] = useState<'news' | 'earnings' | 'journal'>(initialRoute.intel);
  const [systemSubTab, setSystemSubTab] = useState<'risk' | 'strategies' | 'gateway'>(initialRoute.system);
  const [activeProfile, setActiveProfile] = useState<PaperProfileId>(() => {
    try {
      const saved = localStorage.getItem('vantage_profile');
      if (saved === 'default' || saved === 'live_pilot') return saved;
    } catch {
      // Ignore storage errors
    }
    return 'default';
  });
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [confirmState, setConfirmState] = useState<{
    isOpen: boolean;
    title: string;
    message: string;
    confirmLabel?: string;
    variant?: 'danger' | 'default';
    onConfirm: () => void;
  }>({
    isOpen: false,
    title: '',
    message: '',
    onConfirm: () => {},
  });

  const addToast = (message: string, tone: ToastItem['tone'] = 'info') => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts((prev) => [...prev.slice(-3), { id, message, tone }]);
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 4200);
  };

  useEffect(() => {
    const nextHash =
      activeTab === 'intel'
        ? `#intel/${intelSubTab}`
        : activeTab === 'system'
        ? `#system/${systemSubTab}`
        : `#${activeTab}`;
    if (window.location.hash !== nextHash) {
      window.history.replaceState(null, '', nextHash);
    }
  }, [activeTab, intelSubTab, systemSubTab]);

  useEffect(() => {
    const onHashChange = () => {
      const parsed = parseRouteHash();
      setActiveTab(parsed.tab);
      setIntelSubTab(parsed.intel);
      setSystemSubTab(parsed.system);
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, []);

  const handleProfileChange = (profile: PaperProfileId) => {
    setActiveProfile(profile);
    try {
      localStorage.setItem('vantage_profile', profile);
    } catch {
      // Ignore storage errors
    }
    addToast(
      profile === 'live_pilot'
        ? 'Switched to Live Pilot profile (₹25,000)'
        : 'Switched to Default Paper profile (₹1,00,000)',
      'info'
    );
  };
  const [isShortcutsOpen, setIsShortcutsOpen] = useState<boolean>(false);
  const [isCmdkOpen, setIsCmdkOpen] = useState<boolean>(false);
  const [isMobileNavOpen, setIsMobileNavOpen] = useState<boolean>(false);
  const [isOperatorUnlocked, setIsOperatorUnlocked] = useState<boolean>(() =>
    Boolean(getOperatorToken())
  );
  const [isUnlockModalOpen, setIsUnlockModalOpen] = useState<boolean>(false);
  const isMock = isMockApiMode();
  const [pollingActive, setPollingActive] = useState<boolean>(() =>
    isMock || (typeof document !== 'undefined' && !document.hidden && isNseTickWindow())
  );

  useEffect(() => {
    const refreshPolling = () => {
      setPollingActive(isMock || (!document.hidden && isNseTickWindow()));
    };
    document.addEventListener('visibilitychange', refreshPolling);
    const timer = setInterval(refreshPolling, 60000);
    return () => {
      document.removeEventListener('visibilitychange', refreshPolling);
      clearInterval(timer);
    };
  }, [isMock]);

  useEffect(() => {
    const onUnauthorized = () => {
      setIsOperatorUnlocked(false);
      addToast('Session locked: invalid or expired operator credentials.', 'danger');
    };
    window.addEventListener('vantage:unauthorized', onUnauthorized);
    return () => window.removeEventListener('vantage:unauthorized', onUnauthorized);
  }, []);

  useEffect(() => {
    if (!isOperatorUnlocked) return;
    let idleTimer: ReturnType<typeof setTimeout>;
    const resetIdle = () => {
      clearTimeout(idleTimer);
      idleTimer = setTimeout(() => {
        clearOperatorToken();
        setIsOperatorUnlocked(false);
        addToast('Locked to Read-Only mode due to 15m inactivity.', 'info');
      }, 15 * 60 * 1000);
    };
    resetIdle();
    window.addEventListener('pointerdown', resetIdle);
    window.addEventListener('keydown', resetIdle);
    return () => {
      clearTimeout(idleTimer);
      window.removeEventListener('pointerdown', resetIdle);
      window.removeEventListener('keydown', resetIdle);
    };
  }, [isOperatorUnlocked]);

  const requireOperator = (): boolean => {
    if (isOperatorUnlocked) return true;
    addToast('Read-only mode: unlock Operator access to make changes.', 'info');
    setIsUnlockModalOpen(true);
    return false;
  };

  const handleToggleOperatorLock = useCallback(() => {
    if (isOperatorUnlocked) {
      clearOperatorToken();
      setIsOperatorUnlocked(false);
      addToast('Locked to Read-Only mode.', 'info');
    } else {
      setIsUnlockModalOpen(true);
    }
  }, [isOperatorUnlocked]);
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
  const [isWatchlistOpen, setIsWatchlistOpen] = useState<boolean>(false);
  const qc = useQueryClient();
  const stream = useVantageStream();

  useTerminalShortcuts({
    onTabChange: setActiveTab,
    onToggleHelp: () => setIsShortcutsOpen((prev) => !prev),
    onToggleCommandPalette: () => setIsCmdkOpen((prev) => !prev),
    onEscape: () => {
      setIsShortcutsOpen(false);
      setIsCmdkOpen(false);
    },
  });

  const commands = useMemo<CommandItem[]>(() => {
    const navCommands: CommandItem[] = [
      { id: 'nav-overview', label: 'Overview', group: 'Workspace', hint: '1', icon: 'grid', action: () => setActiveTab('overview') },
      { id: 'nav-positions', label: 'Positions & Orders', group: 'Workspace', hint: '2', icon: 'layers', action: () => setActiveTab('positions') },
      { id: 'nav-charts', label: 'Charts', group: 'Workspace', hint: '3', icon: 'candlestick', action: () => setActiveTab('charts') },
      { id: 'nav-news', label: 'News Feed', group: 'Research & Intel', hint: '4', icon: 'newspaper', action: () => { setActiveTab('intel'); setIntelSubTab('news'); } },
      { id: 'nav-earnings', label: 'Earnings & Blackouts', group: 'Research & Intel', icon: 'calendar', action: () => { setActiveTab('intel'); setIntelSubTab('earnings'); } },
      { id: 'nav-journal', label: 'Decision Journal', group: 'Research & Intel', icon: 'book', action: () => { setActiveTab('intel'); setIntelSubTab('journal'); } },
      { id: 'nav-backtest', label: 'Backtest Lab', group: 'Workspace', hint: '5', icon: 'flask', action: () => setActiveTab('backtest') },
      { id: 'nav-risk', label: 'Risk Console', group: 'System & Risk', hint: '6', icon: 'shield', action: () => { setActiveTab('system'); setSystemSubTab('risk'); } },
      { id: 'nav-strategies', label: 'Strategy Controls', group: 'System & Risk', icon: 'sliders', action: () => { setActiveTab('system'); setSystemSubTab('strategies'); } },
      { id: 'nav-gateway', label: 'Live Gateway', group: 'System & Risk', icon: 'server', action: () => { setActiveTab('system'); setSystemSubTab('gateway'); } },
    ];
    const actionCommands: CommandItem[] = [
      { id: 'act-auth', label: isOperatorUnlocked ? 'Lock to Read-Only Mode' : 'Unlock Operator Controls', group: 'Security', icon: isOperatorUnlocked ? 'lock' : 'unlock', action: handleToggleOperatorLock },
      { id: 'act-theme', label: theme === 'dark' ? 'Switch to Light Mode' : 'Switch to Monochrome Dark Mode', group: 'Appearance', icon: theme === 'dark' ? 'sun' : 'moon', action: () => setTheme((p) => (p === 'dark' ? 'light' : 'dark')) },
      { id: 'act-watchlist', label: isWatchlistOpen ? 'Hide Watchlist' : 'Show NIFTY 50 Watchlist', group: 'View', icon: 'activity', action: () => setIsWatchlistOpen((p) => !p) },
      { id: 'act-shortcuts', label: 'Keyboard Shortcuts', group: 'Help', hint: '?', icon: 'info', action: () => setIsShortcutsOpen(true) },
    ];
    const symbolCommands: CommandItem[] = ['RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'ICICIBANK', 'SBIN', 'BHARTIARTL', 'ITC'].map((sym) => ({
      id: `sym-${sym}`,
      label: `Chart: ${sym}`,
      group: 'NIFTY 50',
      icon: 'candlestick',
      action: () => {
        setSelectedSymbol(sym);
        setActiveTab('charts');
      },
    }));
    return [...navCommands, ...actionCommands, ...symbolCommands];
  }, [theme, isWatchlistOpen, isOperatorUnlocked, handleToggleOperatorLock]);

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

  const { data: health, isError: healthError } = useQuery({
    queryKey: ['health'],
    queryFn: api.getHealth,
    refetchInterval: pollingActive ? 5000 : false,
  });

  const { data: systemStatus, isError: statusError } = useQuery({
    queryKey: ['systemStatus'],
    queryFn: api.getSystemStatus,
    refetchInterval: pollingActive ? 5000 : false,
  });

  const { data: profiles } = useQuery({
    queryKey: ['profiles'],
    queryFn: api.getProfiles,
  });

  const { data: universeList } = useQuery({
    queryKey: ['universe', activeProfile],
    queryFn: () => api.getUniverse(activeProfile),
    refetchInterval: pollingActive ? 30000 : false,
  });

  const { data: portfolio } = useQuery({
    queryKey: ['portfolio', activeProfile],
    queryFn: () => api.getPortfolioSummary(activeProfile),
    refetchInterval: pollingActive ? stopOn404(5000) : false,
  });

  const { data: positions } = useQuery({
    queryKey: ['positions', activeProfile],
    queryFn: () => api.getPositions(activeProfile),
    refetchInterval: pollingActive ? stopOn404(5000) : false,
  });

  const { data: orders } = useQuery({
    queryKey: ['orders', activeProfile],
    queryFn: () => api.getOrders(activeProfile),
    refetchInterval: pollingActive ? stopOn404(5000) : false,
  });

  const { data: tradeHistory } = useQuery({
    queryKey: ['tradeHistory', activeProfile],
    queryFn: () => api.getTradeHistory(activeProfile),
    refetchInterval: pollingActive ? stopOn404(10000) : false,
  });

  const { data: configList } = useQuery({
    queryKey: ['configList'],
    queryFn: api.getConfig,
  });

  const { data: riskMetrics } = useQuery({
    queryKey: ['riskMetrics'],
    queryFn: api.getRiskMetrics,
    refetchInterval: pollingActive ? stopOn404(5000) : false,
  });

  const { data: newsList } = useQuery({
    queryKey: ['news'],
    queryFn: api.getNews,
    refetchInterval: pollingActive ? stopOn404(10000) : false,
  });

  const { data: decisionsList } = useQuery({
    queryKey: ['decisionJournal'],
    queryFn: api.getDecisionJournal,
    refetchInterval: pollingActive ? stopOn404(10000) : false,
  });

  const { data: earningsList } = useQuery({
    queryKey: ['earnings'],
    queryFn: api.getEarningsCalendar,
    refetchInterval: pollingActive ? stopOn404(10000) : false,
  });

  const [activeBacktestId, setActiveBacktestId] = useState<string>('');

  const { data: backtestRuns } = useQuery({
    queryKey: ['backtestRuns'],
    queryFn: api.getBacktestRuns,
  });

  const effectiveBacktestId =
    backtestRuns && backtestRuns.some((r) => r.id === activeBacktestId)
      ? activeBacktestId
      : backtestRuns?.[0]?.id ?? '';

  const { data: backtestDetail } = useQuery({
    queryKey: ['backtestDetail', effectiveBacktestId],
    queryFn: () => api.getBacktestDetail(effectiveBacktestId),
    enabled: Boolean(effectiveBacktestId),
  });

  const { data: gatewayStatus } = useQuery({
    queryKey: ['gatewayStatus'],
    queryFn: api.getGatewayStatus,
    refetchInterval: pollingActive ? stopOn404(5000) : false,
  });

  const { data: liveGates } = useQuery({
    queryKey: ['liveGates'],
    queryFn: api.getLiveGates,
  });

  const { data: reconciliation } = useQuery({
    queryKey: ['reconciliation'],
    queryFn: api.getReconciliation,
    refetchInterval: pollingActive ? stopOn404(10000) : false,
  });

  const handleArmGateway = async (req: LiveArmRequest): Promise<LiveArmResponse> => {
    if (!requireOperator()) {
      return { success: false, mode: gatewayStatus?.mode ?? 'PAPER', message: 'Operator unlock required', armed_at: '' };
    }
    const res = await api.armLiveGateway(req);
    qc.invalidateQueries({ queryKey: ['gatewayStatus'] });
    return res;
  };

  const handleDisarmGateway = async (): Promise<LiveArmResponse> => {
    if (!requireOperator()) {
      return { success: false, mode: gatewayStatus?.mode ?? 'PAPER', message: 'Operator unlock required', armed_at: '' };
    }
    const res = await api.disarmLiveGateway();
    qc.invalidateQueries({ queryKey: ['gatewayStatus'] });
    return res;
  };

  const handleRequestDailyToken = async () => {
    if (!requireOperator()) return { status: 'EXPIRED' as const };
    const res = await api.requestDailyToken();
    qc.invalidateQueries({ queryKey: ['gatewayStatus'] });
    return res;
  };

  const handleVerifyDailyToken = async (otp: string) => {
    if (!requireOperator()) return { status: 'EXPIRED' as const };
    const res = await api.verifyDailyToken(otp);
    qc.invalidateQueries({ queryKey: ['gatewayStatus'] });
    return res;
  };

  const handleTriggerReconcile = async () => {
    if (!requireOperator()) return reconciliation!;
    const res = await api.triggerReconcile();
    qc.invalidateQueries({ queryKey: ['reconciliation'] });
    return res;
  };

  const handleSaveNewRun = (summary: BacktestSummary, detail: BacktestDetail) => {
    if (!requireOperator()) return;
    const updated = [summary, ...(backtestRuns || [])];
    qc.setQueryData(['backtestRuns'], updated);
    qc.setQueryData(['backtestDetail', summary.id], detail);
    api.saveBacktestRuns(updated);
    api.saveBacktestDetail(summary.id, detail);
    setActiveBacktestId(summary.id);
  };

  const handleTriggerBacktestRun = async (req: import('./types/api').BacktestRunRequest) => {
    if (!requireOperator()) return;
    const created = await api.triggerBacktestRun(req);
    await qc.invalidateQueries({ queryKey: ['backtestRuns'] });
    setActiveBacktestId(created.id);
    await qc.invalidateQueries({ queryKey: ['backtestDetail', created.id] });
    addToast(`Backtest "${created.name}" completed (${created.total_trades} trades).`, 'info');
  };

  const handleKillSwitch = () => {
    if (!requireOperator()) return;
    if (!isMock) {
      addToast('Web kill-switch is not yet wired to the backend. Use Telegram /kill to halt the engine immediately.', 'info');
      return;
    }
    addToast('HALT TRIGGERED: Halting bot ticks and closing open orders.', 'danger');
  };

  const handleUpdatePositions = (newPositions: Position[]) => {
    if (!requireOperator()) return;
    qc.setQueryData(['positions', activeProfile], newPositions);
    if (isMock) api.savePositions(newPositions);
  };

  const handleUpdateOrders = (newOrders: Order[]) => {
    if (!requireOperator()) return;
    qc.setQueryData(['orders', activeProfile], newOrders);
    if (isMock) api.saveOrders(newOrders);
  };

  const handleUpdateTradeHistory = (newHistory: ClosedPosition[]) => {
    if (!requireOperator()) return;
    qc.setQueryData(['tradeHistory', activeProfile], newHistory);
    if (isMock) api.saveTradeHistory(newHistory);
  };

  const handleSaveConfigKey = async (
    key: string,
    newValue: number | string | boolean,
    expectedVersion: number,
    reason: string
  ): Promise<ConfigUpdateResponse> => {
    if (!requireOperator()) {
      throw new Error('Operator unlock required');
    }
    try {
      const res = await api.updateConfig(key, {
        value: newValue,
        expected_version: expectedVersion,
        reason,
      });
      if (res.status === 'APPLIED') {
        qc.setQueryData<typeof configList>(['configList'], (prev) =>
          prev ? prev.map((item) => (item.key === key ? res.entry : item)) : [res.entry]
        );
        addToast(`Configuration ${key} updated (v${res.entry.version}).`, 'success');
      } else {
        addToast(
          `Telegram 2FA confirmation requested for ${key} (${res.change_request_id ?? 'pending'}).`,
          'info'
        );
      }
      return res;
    } catch (err) {
      if (err instanceof ApiHttpError && err.status === 409) {
        qc.invalidateQueries({ queryKey: ['configList'] });
      }
      throw err;
    }
  };

  const handleUpdateRiskMetrics = (newMetrics: RiskMetricsResponse) => {
    if (!requireOperator()) return;
    qc.setQueryData(['riskMetrics'], newMetrics);
    api.saveRiskMetrics(newMetrics);
  };

  const handleUpdateNews = (newNews: NewsItem[]) => {
    if (!requireOperator()) return;
    qc.setQueryData(['news'], newNews);
    api.saveNews(newNews);
  };

  const handleUpdateDecisions = (newDecisions: DecisionJournalEntry[]) => {
    if (!requireOperator()) return;
    qc.setQueryData(['decisionJournal'], newDecisions);
    api.saveDecisionJournal(newDecisions);
  };

  const handleUpdateEarnings = (newEarnings: EarningsEvent[]) => {
    if (!requireOperator()) return;
    qc.setQueryData(['earnings'], newEarnings);
    api.saveEarningsCalendar(newEarnings);
  };

  const activeBlackoutsCount = earningsList?.filter((e) => e.blackout_active).length ?? 0;

  const handleFlattenAll = () => {
    if (!requireOperator()) return;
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
    if (!requireOperator()) return;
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
    if (!requireOperator()) return;
    setConfirmState({
      isOpen: true,
      title: 'Reset Demo State',
      message: 'Reset demo portfolio, orders, and configuration back to initial default state?',
      confirmLabel: 'Reset Demo',
      variant: 'danger',
      onConfirm: () => {
        setConfirmState((prev) => ({ ...prev, isOpen: false }));
        api.resetDemoData();
        qc.invalidateQueries();
        window.location.reload();
      },
    });
  };

  const displayPortfolio = useMemo<PortfolioSummary | undefined>(() => {
    if (portfolio) {
      if (!isMock || activeProfile === 'default') return portfolio;
      // Scale mock ₹1L profile proportionally to ₹25K live_pilot profile
      return {
        ...portfolio,
        initial_capital_paise: Math.round(portfolio.initial_capital_paise * 0.25),
        total_equity_paise: Math.round(portfolio.total_equity_paise * 0.25),
        available_margin_paise: Math.round(portfolio.available_margin_paise * 0.25),
        day_pnl_paise: Math.round(portfolio.day_pnl_paise * 0.25),
      };
    }

    const activeProfileObj = profiles?.find((p) => p.id === activeProfile) ?? profiles?.[0];
    if (!activeProfileObj) return undefined;

    return {
      initial_capital_paise: activeProfileObj.starting_capital_paise,
      total_equity_paise: activeProfileObj.starting_capital_paise,
      available_margin_paise: activeProfileObj.starting_capital_paise,
      day_pnl_paise: 0,
      day_pnl_pct: 0,
      currency: 'INR',
      open_positions_count: positions?.length ?? 0,
    };
  }, [portfolio, profiles, activeProfile, isMock, positions?.length]);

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
        onOpenCommandPalette={() => setIsCmdkOpen(true)}
        isOperatorUnlocked={isOperatorUnlocked}
        onToggleOperatorLock={handleToggleOperatorLock}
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
          activeProfile={activeProfile}
          onProfileChange={handleProfileChange}
          openPositionsCount={positions?.length ?? 0}
          activeBlackoutsCount={activeBlackoutsCount}
          isLiveArmed={gatewayStatus?.mode === 'LIVE_ARMED'}
          equityPaise={displayPortfolio?.total_equity_paise}
          dayPnlPaise={displayPortfolio?.day_pnl_paise}
          dayPnlPct={displayPortfolio?.day_pnl_pct}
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
          universe={universeList}
          positions={positions}
          decisions={decisionsList}
          earnings={earningsList}
          isOpen={isWatchlistOpen}
          onToggle={() => setIsWatchlistOpen(!isWatchlistOpen)}
        />

        {/* Main Content Body */}
        <main className="main-content">
        {!isMock && (healthError || statusError) && (
          <div
            role="alert"
            style={{
              marginBottom: '16px',
              padding: '10px 14px',
              borderRadius: '8px',
              backgroundColor: 'var(--loss-subtle)',
              border: '1px solid var(--loss-border)',
              color: 'var(--loss)',
              fontSize: '12px',
              fontWeight: 600,
            }}
          >
            API Disconnected: Unable to reach live backend. Trading data may be stale.
          </div>
        )}
        <div key={`${activeTab}-${intelSubTab}-${systemSubTab}`} className="v-view-enter">
        <Suspense fallback={<div className="v-view-loading">Loading workspace…</div>}>
        {activeTab === 'overview' && (
          <OverviewView
            portfolio={displayPortfolio}
            systemStatus={systemStatus}
            positions={positions}
            onNavigateToPositions={() => setActiveTab('positions')}
            onSelectSymbol={(sym) => {
              setSelectedSymbol(sym);
              setActiveTab('charts');
            }}
            onToast={addToast}
            onRequestConfirm={(opts) => {
              if (!requireOperator()) return;
              setConfirmState({
                isOpen: true,
                title: opts.title,
                message: opts.message,
                confirmLabel: opts.confirmLabel,
                variant: 'danger',
                onConfirm: () => {
                  setConfirmState((prev) => ({ ...prev, isOpen: false }));
                  opts.onConfirm();
                },
              });
            }}
            connectionStatus={stream.connectionStatus}
            lastPulse={stream.lastPulse}
            tickLatencyMs={stream.tickLatencyMs}
            activities={stream.activities}
            triggerManualTick={() => {
              if (!requireOperator()) return;
              stream.triggerManualTick();
            }}
            onSquareOffPosition={handleSquareOffSingle}
            onFlattenAll={handleFlattenAll}
          />
        )}

        {activeTab === 'positions' && (
          <PositionsView
            positions={positions}
            orders={orders}
            tradeHistory={tradeHistory}
            portfolio={displayPortfolio}
            onUpdatePositions={handleUpdatePositions}
            onUpdateOrders={handleUpdateOrders}
            onUpdateTradeHistory={handleUpdateTradeHistory}
            onFlattenAll={handleFlattenAll}
            canMutate={requireOperator}
            onRequestConfirm={(opts) => {
              if (!requireOperator()) return;
              setConfirmState({
                isOpen: true,
                title: opts.title,
                message: opts.message,
                confirmLabel: opts.confirmLabel,
                variant: 'danger',
                onConfirm: () => {
                  setConfirmState((prev) => ({ ...prev, isOpen: false }));
                  opts.onConfirm();
                },
              });
            }}
          />
        )}

        {activeTab === 'charts' && (
          <ChartsView
            selectedSymbol={selectedSymbol}
            onSelectSymbol={setSelectedSymbol}
            positions={positions}
            tradeHistory={tradeHistory}
            decisions={decisionsList}
            pollingActive={pollingActive}
          />
        )}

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
              <NewsView news={newsList} onUpdateNews={handleUpdateNews} canMutate={requireOperator} />
            )}
            {intelSubTab === 'earnings' && (
              <EarningsView earnings={earningsList} onUpdateEarnings={handleUpdateEarnings} canMutate={requireOperator} />
            )}
            {intelSubTab === 'journal' && (
              <JournalView decisions={decisionsList} onUpdateDecisions={handleUpdateDecisions} />
            )}
          </SegmentedWorkspace>
        )}

        {activeTab === 'backtest' && (
          <BacktestView
            runs={backtestRuns}
            activeRunDetail={backtestDetail ?? undefined}
            onSelectRun={setActiveBacktestId}
            onSaveNewRun={handleSaveNewRun}
            onTriggerLiveRun={handleTriggerBacktestRun}
            canMutate={requireOperator}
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
                riskMetrics={riskMetrics ?? undefined}
                onUpdateRiskMetrics={handleUpdateRiskMetrics}
                canMutate={requireOperator}
                portfolio={displayPortfolio}
              />
            )}
            {systemSubTab === 'strategies' && (
              <StrategiesView
                configList={configList}
                onSaveConfigKey={handleSaveConfigKey}
                canMutate={requireOperator}
                isReadOnly={!isOperatorUnlocked}
              />
            )}
            {systemSubTab === 'gateway' && (
              <GatewayView
                status={gatewayStatus ?? undefined}
                gates={liveGates}
                reconciliation={reconciliation ?? undefined}
                onArmGateway={handleArmGateway}
                onDisarmGateway={handleDisarmGateway}
                onRequestDailyToken={handleRequestDailyToken}
                onVerifyDailyToken={handleVerifyDailyToken}
                onTriggerReconcile={handleTriggerReconcile}
                canMutate={requireOperator}
              />
            )}
          </SegmentedWorkspace>
        )}
        </Suspense>
        </div>
      </main>
    </div>

    {/* Dockable Bottom Ledger (hidden when already on Positions & Orders) */}
    {activeTab !== 'positions' && (
      <DockableLedger
        positions={positions}
        orders={orders}
        reconciliation={reconciliation ?? undefined}
        onSquareOff={(posId) => {
          if (!requireOperator()) return;
          const p = positions?.find((item) => item.id === posId);
          if (!p) return;
          setConfirmState({
            isOpen: true,
            title: `Square Off ${p.symbol}`,
            message: `Close open position for ${p.symbol} (${p.quantity} shares) at market?`,
            confirmLabel: 'Square Off',
            variant: 'danger',
            onConfirm: () => {
              setConfirmState((prev) => ({ ...prev, isOpen: false }));
              handleSquareOffSingle(posId);
              addToast(`Position ${p.symbol} squared off.`, 'success');
            },
          });
        }}
        onFlattenAll={() => {
          if (!requireOperator()) return;
          setConfirmState({
            isOpen: true,
            title: 'Emergency Flatten All',
            message: 'Square off all open positions immediately at market?',
            confirmLabel: 'Flatten All',
            variant: 'danger',
            onConfirm: () => {
              setConfirmState((prev) => ({ ...prev, isOpen: false }));
              handleFlattenAll();
              addToast('All open positions squared off.', 'danger');
            },
          });
        }}
        onSelectSymbol={(sym) => {
          setSelectedSymbol(sym);
          setActiveTab('charts');
        }}
      />
    )}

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
          {isMock && (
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
          )}
          <span className="tnum">Live Gateway &amp; Institutional Risk Gates · Cloudflare Pages</span>
        </div>
      </footer>

      {/* Keyboard Shortcuts Cheat Sheet Modal */}
      <ShortcutsModal
        isOpen={isShortcutsOpen}
        onClose={() => setIsShortcutsOpen(false)}
      />

      {/* Command Palette (⌘K / Ctrl+K) */}
      <CommandPalette
        isOpen={isCmdkOpen}
        onClose={() => setIsCmdkOpen(false)}
        commands={commands}
      />

      {/* Styled Confirmation Dialog */}
      <ConfirmDialog
        isOpen={confirmState.isOpen}
        title={confirmState.title}
        message={confirmState.message}
        confirmLabel={confirmState.confirmLabel}
        variant={confirmState.variant}
        onConfirm={confirmState.onConfirm}
        onCancel={() => setConfirmState((prev) => ({ ...prev, isOpen: false }))}
      />

      {/* Operator Unlock Modal */}
      <OperatorUnlockModal
        isOpen={isUnlockModalOpen}
        onClose={() => setIsUnlockModalOpen(false)}
        onUnlock={(token) => {
          setOperatorToken(token);
          setIsOperatorUnlocked(true);
          addToast('Operator controls unlocked for this session.', 'success');
        }}
      />

      {/* Non-Blocking Toast Notifications */}
      <ToastStack
        toasts={toasts}
        onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))}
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
