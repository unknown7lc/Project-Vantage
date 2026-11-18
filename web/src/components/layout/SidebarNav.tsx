import { useEffect, useRef, useState } from 'react';
import { Icon, type IconName } from '../common/Icon';
import './SidebarNav.css';

export type TabId =
  | 'overview'
  | 'positions'
  | 'charts'
  | 'intel'
  | 'backtest'
  | 'system';

export interface TabItem {
  id: TabId;
  label: string;
  hotkey: string;
  icon: IconName;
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
      { id: 'overview', label: 'Overview', hotkey: '1', icon: 'grid' },
      { id: 'positions', label: 'Positions & Orders', hotkey: '2', icon: 'layers' },
      { id: 'charts', label: 'Charts', hotkey: '3', icon: 'candlestick' },
    ],
  },
  {
    id: 'research',
    name: 'Research',
    tabs: [
      { id: 'intel', label: 'Research & Intel', hotkey: '4', icon: 'newspaper' },
      { id: 'backtest', label: 'Backtest Lab', hotkey: '5', icon: 'flask' },
    ],
  },
  {
    id: 'governance',
    name: 'Controls',
    tabs: [
      { id: 'system', label: 'System & Risk', hotkey: '6', icon: 'shield' },
    ],
  },
];

const SIDEBAR_STORAGE_KEY = 'vantage_sidebar_collapsed';

export type PaperProfileId = 'default' | 'live_pilot';

interface SidebarNavProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
  activeProfile?: PaperProfileId;
  onProfileChange?: (profile: PaperProfileId) => void;
  openPositionsCount?: number;
  activeBlackoutsCount?: number;
  isLiveArmed?: boolean;
  equityPaise?: number;
  dayPnlPaise?: number;
  dayPnlPct?: number;
  isMobileOpen?: boolean;
  onCloseMobile?: () => void;
  onOpenShortcuts?: () => void;
}

export function SidebarNav({
  activeTab,
  onTabChange,
  activeProfile = 'default',
  onProfileChange,
  openPositionsCount = 0,
  activeBlackoutsCount = 0,
  isLiveArmed = false,
  equityPaise,
  dayPnlPaise,
  dayPnlPct,
  isMobileOpen = false,
  onCloseMobile,
  onOpenShortcuts,
}: SidebarNavProps) {
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try {
      const saved = localStorage.getItem(SIDEBAR_STORAGE_KEY);
      if (saved !== null) return saved === 'true';
    } catch {
      // Ignore storage errors in restricted environments
    }
    return typeof window !== 'undefined' ? window.innerWidth < 1100 : false;
  });

  const dialogRef = useRef<HTMLDialogElement>(null);
  const sheetRef = useRef<HTMLDivElement>(null);

  const toggleCollapsed = () => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem(SIDEBAR_STORAGE_KEY, String(next));
      } catch {
        // Ignore storage errors
      }
      return next;
    });
  };

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    if (isMobileOpen && !dialog.open) {
      dialog.showModal();
    } else if (!isMobileOpen && dialog.open) {
      dialog.close();
    }
  }, [isMobileOpen]);

  const isPnlPositive = (dayPnlPaise ?? 0) >= 0;

  const getBadge = (tab: TabItem): number | string | undefined => {
    if (tab.id === 'positions' && openPositionsCount > 0) return openPositionsCount;
    if (tab.id === 'intel' && activeBlackoutsCount > 0) return activeBlackoutsCount;
    if (tab.id === 'system' && isLiveArmed) return 'LIVE';
    return tab.badge;
  };

  const renderNavList = (isDrawer: boolean) => (
    <div className="v-sidebar__clusters">
      {TAB_CLUSTERS.map((cluster, cIdx) => (
        <div key={cluster.id} className="v-sidebar__cluster" role="group" aria-label={cluster.name}>
          {(!collapsed || isDrawer) ? (
            <div className="v-sidebar__cluster-label">{cluster.name}</div>
          ) : (
            cIdx > 0 && <div className="v-sidebar__cluster-divider" aria-hidden="true" />
          )}

          {cluster.tabs.map((tab) => {
            const isActive = activeTab === tab.id;
            const badgeCount = getBadge(tab);

            return (
              <button
                key={tab.id}
                type="button"
                className={`v-sidebar__item ${isActive ? 'is-active' : ''}`}
                aria-current={isActive ? 'page' : undefined}
                onClick={() => {
                  onTabChange(tab.id);
                  if (isDrawer) onCloseMobile?.();
                }}
                title={`${tab.label} (${tab.hotkey})`}
              >
                <span className="v-sidebar__icon">
                  <Icon name={tab.icon} size={15} />
                </span>
                {(!collapsed || isDrawer) && (
                  <>
                    <span className="v-sidebar__label">{tab.label}</span>
                    <span className="v-sidebar__meta">
                      {badgeCount !== undefined ? (
                        <span
                          className={`v-sidebar__badge tnum ${
                            tab.id === 'system' && isLiveArmed ? 'v-sidebar__badge--live' : ''
                          }`}
                        >
                          {badgeCount}
                        </span>
                      ) : (
                        <span className="v-sidebar__hotkey">{tab.hotkey}</span>
                      )}
                    </span>
                  </>
                )}
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );

  const renderPortfolioCard = (isDrawer: boolean) => {
    if (collapsed && !isDrawer) return null;
    if (equityPaise === undefined && !onProfileChange) return null;
    return (
      <div className="v-sidebar__portfolio font-mono">
        {onProfileChange && (
          <div className="v-sidebar__profile-switch" role="group" aria-label="Paper Profile">
            <button
              type="button"
              className={`v-sidebar__profile-btn ${activeProfile === 'default' ? 'is-active' : ''}`}
              onClick={() => onProfileChange('default')}
              title="Default Paper Account (₹1,00,000)"
            >
              Default ₹1L
            </button>
            <button
              type="button"
              className={`v-sidebar__profile-btn ${activeProfile === 'live_pilot' ? 'is-active' : ''}`}
              onClick={() => onProfileChange('live_pilot')}
              title="Live Pilot Paper Account (₹25,000)"
            >
              Pilot ₹25K
            </button>
          </div>
        )}
        {equityPaise !== undefined && (
          <>
            <div className="v-sidebar__portfolio-row">
              <span className="v-sidebar__portfolio-label">EQUITY</span>
              <span className="v-sidebar__portfolio-val tnum font-bold">
                ₹{(equityPaise / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
              </span>
            </div>
            {dayPnlPaise !== undefined && (
              <div className="v-sidebar__portfolio-row">
                <span className="v-sidebar__portfolio-label">DAY P&amp;L</span>
                <span className={`v-sidebar__portfolio-val tnum font-bold ${isPnlPositive ? 'text-gain' : 'text-loss'}`}>
                  {isPnlPositive ? '+' : ''}₹{(dayPnlPaise / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                  {dayPnlPct !== undefined && ` (${isPnlPositive ? '+' : ''}${dayPnlPct.toFixed(2)}%)`}
                </span>
              </div>
            )}
          </>
        )}
      </div>
    );
  };

  return (
    <>
      {/* Desktop Collapsible Sidebar Rail */}
      <aside
        className={`v-sidebar ${collapsed ? 'is-collapsed' : ''}`}
        aria-label="Primary Navigation"
      >
        <div className="v-sidebar__top">
          {!collapsed && <span className="v-sidebar__heading">Workspaces</span>}
          <button
            type="button"
            className="v-sidebar__collapse-btn"
            onClick={toggleCollapsed}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            <Icon name="panel-left" size={15} />
          </button>
        </div>

        <nav className="v-sidebar__nav">{renderNavList(false)}</nav>

        <div className="v-sidebar__footer">
          {renderPortfolioCard(false)}
          {onOpenShortcuts && (
            <button
              type="button"
              className="v-sidebar__shortcut-btn"
              onClick={onOpenShortcuts}
              title="Keyboard shortcuts (? or h)"
            >
              <span className="v-sidebar__hotkey-pill">?</span>
              {!collapsed && <span>Shortcuts</span>}
            </button>
          )}
        </div>
      </aside>

      {/* Mobile Top-Layer Navigation Drawer */}
      <dialog
        ref={dialogRef}
        id="v-mobile-nav-drawer"
        className="v-sidebar-dialog"
        aria-label="Navigation drawer"
        onCancel={(e) => {
          e.preventDefault();
          onCloseMobile?.();
        }}
        onClick={(e) => {
          if (sheetRef.current && !sheetRef.current.contains(e.target as Node)) {
            onCloseMobile?.();
          }
        }}
      >
        <div ref={sheetRef} className="v-sidebar-dialog__sheet">
          <div className="v-sidebar-dialog__header">
            <span className="v-sidebar-dialog__brand">Project Vantage</span>
            <button
              type="button"
              className="v-sidebar-dialog__close"
              onClick={onCloseMobile}
              aria-label="Close navigation menu"
              autoFocus
            >
              <Icon name="cross" size={16} />
            </button>
          </div>
          <nav className="v-sidebar__nav">{renderNavList(true)}</nav>
          <div className="v-sidebar__footer">
            {renderPortfolioCard(true)}
            {onOpenShortcuts && (
              <button
                type="button"
                className="v-sidebar__shortcut-btn"
                onClick={() => {
                  onCloseMobile?.();
                  onOpenShortcuts();
                }}
              >
                <span className="v-sidebar__hotkey-pill">?</span>
                <span>Keyboard Shortcuts</span>
              </button>
            )}
          </div>
        </div>
      </dialog>
    </>
  );
}
