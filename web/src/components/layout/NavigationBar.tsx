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
  | 'backtest';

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
];

interface NavigationBarProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
  openPositionsCount?: number;
  activeBlackoutsCount?: number;
}

export function NavigationBar({
  activeTab,
  onTabChange,
  openPositionsCount = 0,
  activeBlackoutsCount = 0,
}: NavigationBarProps) {
  return (
    <nav className="v-nav" aria-label="Main Navigation">
      <div className="v-nav__list">
        {TABS.map((tab) => {
          const isActive = activeTab === tab.id;
          const badgeCount =
            tab.id === 'positions' && openPositionsCount > 0
              ? openPositionsCount
              : tab.id === 'earnings' && activeBlackoutsCount > 0
              ? activeBlackoutsCount
              : tab.badge;

          return (
            <button
              key={tab.id}
              type="button"
              className={`v-nav__tab ${isActive ? 'is-active' : ''}`}
              onClick={() => onTabChange(tab.id)}
            >
              <span>{tab.label}</span>
              {badgeCount !== undefined && (
                <span className="v-nav__badge tnum">{badgeCount}</span>
              )}
            </button>
          );
        })}
      </div>
    </nav>
  );
}

