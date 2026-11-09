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

interface TabItem {
  id: TabId;
  label: string;
  badge?: number | string;
}

const TABS: TabItem[] = [
  { id: 'overview', label: 'Overview' },
  { id: 'positions', label: 'Positions & Orders' },
  { id: 'charts', label: 'Charts' },
  { id: 'risk', label: 'Risk Console' },
  { id: 'strategies', label: 'Strategies' },
  { id: 'journal', label: 'Decision Journal' },
  { id: 'news', label: 'News Feed' },
  { id: 'earnings', label: 'Earnings' },
  { id: 'backtest', label: 'Backtest Lab' },
  { id: 'gateway', label: 'Live Gateway' },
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
        {TABS.map((tab, idx) => {
          const isActive = activeTab === tab.id;
          const badgeCount =
            tab.id === 'positions' && openPositionsCount > 0
              ? openPositionsCount
              : tab.id === 'earnings' && activeBlackoutsCount > 0
              ? activeBlackoutsCount
              : tab.id === 'gateway' && isLiveArmed
              ? 'LIVE'
              : tab.badge;
          const hotkeyNum = idx === 9 ? '0' : String(idx + 1);

          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={isActive}
              className={`v-nav__tab ${isActive ? 'is-active' : ''}`}
              onClick={() => onTabChange(tab.id)}
            >
              <span className="v-nav__hotkey" title={`Press ${hotkeyNum} to open`}>
                {hotkeyNum}
              </span>
              <span>{tab.label}</span>
              {badgeCount !== undefined && (
                <span className={`v-nav__badge tnum ${tab.id === 'gateway' && isLiveArmed ? 'v-nav__badge--live' : ''}`}>{badgeCount}</span>
              )}
            </button>
          );
        })}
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
