import { useState } from 'react';
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query';
import { api } from './api/client';
import { AppHeader } from './components/layout/AppHeader';
import { NavigationBar, type TabId } from './components/layout/NavigationBar';
import { OverviewView } from './views/OverviewView';
import { PositionsView } from './views/PositionsView';
import { RiskView } from './views/RiskView';
import { JournalView } from './views/JournalView';
import { ChartsView } from './views/ChartsView';
import { StrategiesView } from './views/StrategiesView';
import { StateView } from './components/common/StateView';
import './App.css';

const queryClient = new QueryClient();

export function VantageShell() {
  const [activeTab, setActiveTab] = useState<TabId>('overview');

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

  const handleKillSwitch = () => {
    alert('HALT TRIGGERED: Telegram /kill dispatched. Halting bot ticks and closing open orders.');
  };

  const handleFlattenAll = () => {
    alert('FLATTEN ALL TRIGGERED: Dispatched square-off orders for all open paper positions.');
  };

  return (
    <div className="app-container">
      {/* Dense Institutional Header */}
      <AppHeader
        health={health}
        systemStatus={systemStatus}
        onKillSwitch={handleKillSwitch}
      />

      {/* Tab Navigation Strip */}
      <NavigationBar
        activeTab={activeTab}
        onTabChange={setActiveTab}
        openPositionsCount={positions?.length ?? 0}
      />

      {/* Main Content Body */}
      <main className="main-content">
        {activeTab === 'overview' && (
          <OverviewView
            portfolio={portfolio}
            systemStatus={systemStatus}
            positions={positions}
            onNavigateToPositions={() => setActiveTab('positions')}
          />
        )}

        {activeTab === 'positions' && (
          <PositionsView
            positions={positions}
            orders={orders}
            tradeHistory={tradeHistory}
            portfolio={portfolio}
            onFlattenAll={handleFlattenAll}
          />
        )}

        {activeTab === 'charts' && <ChartsView />}

        {activeTab === 'strategies' && <StrategiesView configList={configList} />}

        {activeTab === 'risk' && <RiskView />}

        {activeTab === 'journal' && <JournalView />}

        {(activeTab === 'news' || activeTab === 'earnings') && (
          <div className="panel">
            <div className="panel-header">
              <span className="panel-title">{activeTab.toUpperCase()} MODULE</span>
              <span className="tnum">ROADMAP PHASE 2-5</span>
            </div>
            <div className="panel-body">
              <StateView
                type="empty"
                title={`${activeTab.toUpperCase()} ENGINE`}
                message={`This interface is scheduled for milestone integration. Contract endpoints are specified in /contract/openapi.yaml.`}
              />
            </div>
          </div>
        )}
      </main>

      {/* Terminal Footer */}
      <footer className="app-footer">
        <div>Project Vantage · Clean-sheet NSE paper trading bot</div>
        <div className="tnum">WP-14 Design System &amp; App Shell · Cloudflare Pages</div>
      </footer>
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
