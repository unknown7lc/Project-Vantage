import './NavigationBar.css';

export type TabId =
  | 'overview'
  | 'positions'
  | 'charts'
  | 'risk'
  | 'strategies'
  | 'journal'
  | 'news'
  | 'earnings'
  | 'backtest'
  | 'gateway';

export interface TabItem {
  id: TabId;
  label: string;
  hotkey: string;
  badge?: number | string;
}

export interface TabCluster {
  id: string;
  name: string;
  tabs: TabItem[];
}

const TAB_CLUSTERS: TabCluster[] = [
  {
    id: 'trading',
    name: 'Trading Desk',
    tabs: [
      { id: 'overview', label: 'Overview', hotkey: '1' },
      { id: 'positions', label: 'Positions & Orders', hotkey: '2' },
      { id: 'charts', label: 'Charts', hotkey: '3' },
    ],
  },
  {
    id: 'intel',
    name: 'Research & Intel',
    tabs: [
      { id: 'journal', label: 'Decision Journal', hotkey: '4' },
      { id: 'news', label: 'News Feed', hotkey: '5' },
      { id: 'earnings', label: 'Earnings', hotkey: '6' },
      { id: 'backtest', label: 'Backtest Lab', hotkey: '7' },
    ],
  },
  {
    id: 'governance',
    name: 'Governance & System',
    tabs: [
      { id: 'risk', label: 'Risk Console', hotkey: '8' },
      { id: 'strategies', label: 'Strategies', hotkey: '9' },
      { id: 'gateway', label: 'Live Gateway', hotkey: '0' },
    ],
  },
];

interface NavigationBarProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
  openPositionsCount?: number;
  activeBlackoutsCount?: number;
  isLiveArmed?: boolean;
  equityPaise?: number;
  dayPnlPaise?: number;
  dayPnlPct?: number;
}

export function NavigationBar({
  activeTab,
  onTabChange,
  openPositionsCount = 0,
  activeBlackoutsCount = 0,
  isLiveArmed = false,
  equityPaise,
  dayPnlPaise,
  dayPnlPct,
}: NavigationBarProps) {
  const isPnlPositive = (dayPnlPaise ?? 0) >= 0;

  return (
    <nav className="v-nav" aria-label="Main Navigation">
      <div className="v-nav__list" role="tablist">
        {TAB_CLUSTERS.map((cluster, cIdx) => (
          <div key={cluster.id} className="v-nav__cluster" role="group" aria-label={cluster.name}>
            {cIdx > 0 && <div className="v-nav__cluster-divider" aria-hidden="true" />}
            {cluster.tabs.map((tab) => {
              const isActive = activeTab === tab.id;
              const badgeCount =
                tab.id === 'positions' && openPositionsCount > 0
                  ? openPositionsCount
                  : tab.id === 'earnings' && activeBlackoutsCount > 0
                  ? activeBlackoutsCount
                  : tab.id === 'gateway' && isLiveArmed
                  ? 'LIVE'
                  : tab.badge;

              return (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  className={`v-nav__tab ${isActive ? 'is-active' : ''}`}
                  onClick={() => onTabChange(tab.id)}
                  title={`${tab.label} (${cluster.name}) - Hotkey: ${tab.hotkey}`}
                >
                  <span className="v-nav__hotkey" title={`Press ${tab.hotkey} to open`}>
                    {tab.hotkey}
                  </span>
                  <span>{tab.label}</span>
                  {badgeCount !== undefined && (
                    <span className={`v-nav__badge tnum ${tab.id === 'gateway' && isLiveArmed ? 'v-nav__badge--live' : ''}`}>{badgeCount}</span>
                  )}
                </button>
              );
            })}
          </div>
        ))}
      </div>

      {equityPaise !== undefined && (
        <div className="v-nav__kpi font-mono">
          <div className="v-nav__kpi-item">
            <span className="v-nav__kpi-label">EQUITY:</span>
            <span className="v-nav__kpi-val tnum font-bold">
              ₹{(equityPaise / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
            </span>
          </div>

          {dayPnlPaise !== undefined && (
            <div className="v-nav__kpi-item">
              <span className="v-nav__kpi-label">DAY P&amp;L:</span>
              <span className={`v-nav__kpi-val tnum font-bold ${isPnlPositive ? 'text-gain' : 'text-loss'}`}>
                {isPnlPositive ? '+' : ''}₹{(dayPnlPaise / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                {dayPnlPct !== undefined && ` (${isPnlPositive ? '+' : ''}${dayPnlPct.toFixed(2)}%)`}
              </span>
            </div>
          )}
        </div>
      )}
    </nav>
  );
}
