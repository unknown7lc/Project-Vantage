import { useState, useEffect } from 'react';
import { Icon } from '../common/Icon';
import { getMarketSessionInfo, type MarketSessionInfo } from '../../utils/session';
import { isMockApiMode } from '../../utils/operatorAuth';
import type { HealthResponse, SystemStatusResponse, StreamConnectionStatus } from '../../types/api';
import './AppHeader.css';

interface AppHeaderProps {
  health?: HealthResponse;
  systemStatus?: SystemStatusResponse;
  onKillSwitch?: () => void;
  onToggleWatchlist?: () => void;
  onToggleMobileNav?: () => void;
  isMobileNavOpen?: boolean;
  onOpenCommandPalette?: () => void;
  isOperatorUnlocked?: boolean;
  onToggleOperatorLock?: () => void;
  theme?: 'dark' | 'light';
  onToggleTheme?: () => void;
  connectionStatus?: StreamConnectionStatus;
  lastPulse?: number;
  tickLatencyMs?: number;
}

export function AppHeader({
  health,
  systemStatus,
  onKillSwitch,
  onToggleWatchlist,
  onToggleMobileNav,
  isMobileNavOpen = false,
  onOpenCommandPalette,
  isOperatorUnlocked = false,
  onToggleOperatorLock,
  theme = 'dark',
  onToggleTheme,
  connectionStatus = 'connected',
  lastPulse,
  tickLatencyMs,
}: AppHeaderProps) {
  const [sessionInfo, setSessionInfo] = useState<MarketSessionInfo>(getMarketSessionInfo);
  const [killArmed, setKillArmed] = useState<boolean>(false);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  useEffect(() => {
    const interval = setInterval(() => {
      setSessionInfo(getMarketSessionInfo());
      setNowMs(Date.now());
    }, 1000);
    return () => clearInterval(interval);
  }, []);

  const handleKillClick = () => {
    if (!isOperatorUnlocked) {
      onKillSwitch?.();
      return;
    }
    if (!killArmed) {
      setKillArmed(true);
      setTimeout(() => setKillArmed(false), 5000);
    } else {
      setKillArmed(false);
      onKillSwitch?.();
    }
  };

  const isMac =
    typeof navigator !== 'undefined' && /Mac|iPhone|iPad|iPod/i.test(navigator.userAgent);
  const cmdkHint = isMac ? '⌘K' : 'Ctrl K';

  const mode = health?.mode || 'PAPER';
  const isPaper = mode === 'PAPER';
  const isHealthy = health?.status === 'ok';
  const isMock = isMockApiMode();
  const latency: number | null =
    tickLatencyMs && tickLatencyMs > 0
      ? tickLatencyMs
      : (systemStatus?.last_tick_latency_ms ?? (isMock ? 1840 : null));
  const latencyLabel = latency !== null ? `${latency}ms` : '—';
  const streamLabel =
    connectionStatus === 'connected' ? 'Live' : connectionStatus === 'polling' ? 'Polling' : 'Sync';
  const secsAgo = lastPulse ? Math.max(0, Math.floor((nowMs - lastPulse) / 1000)) : null;
  const freshnessLabel = secsAgo === null ? '' : secsAgo < 3 ? ' · Just now' : ` · ${secsAgo}s ago`;

  return (
    <header className="v-header">
      <div className="v-header__left">
        {onToggleMobileNav && (
          <button
            type="button"
            className="v-header__menu-btn"
            onClick={onToggleMobileNav}
            aria-label="Open navigation menu"
            aria-expanded={isMobileNavOpen}
            aria-controls="v-mobile-nav-drawer"
          >
            <Icon name="menu" size={16} />
          </button>
        )}

        <span className="v-header__brand">
          <span className="v-header__brand-prefix">Project </span>Vantage
        </span>

        <span className={`v-header__mode-pill ${isPaper ? 'is-paper' : 'is-live'}`}>
          {isPaper ? 'Paper' : 'Live'}
        </span>
      </div>

      <div
        className="v-header__status-pill"
        title={`SSE: ${streamLabel} · ${sessionInfo.phaseLabel} (${sessionInfo.countdownLabel}) · Tick latency ${latencyLabel}`}
      >
        <span
          key={lastPulse ?? 'init'}
          className={`v-header__indicator ${isHealthy ? 'is-ok' : 'is-degraded'} is-pulsing`}
        />
        <span className="v-header__status-stream">{streamLabel}</span>
        <span className="v-header__dot-sep" aria-hidden="true">·</span>
        <span className={`v-header__session-status ${sessionInfo.isTradingActive ? 'is-active' : ''}`}>
          {sessionInfo.phaseLabel}
        </span>
        <span className="v-header__session-countdown tnum">
          {sessionInfo.countdownLabel}
        </span>
        <span className="v-header__dot-sep" aria-hidden="true">·</span>
        <span className="v-header__latency tnum">{latencyLabel}{freshnessLabel}</span>
      </div>

      <div className="v-header__right">
        {onOpenCommandPalette && (
          <button
            type="button"
            className="v-header__cmdk-btn"
            onClick={onOpenCommandPalette}
            title="Command Palette (⌘K / Ctrl+K)"
            aria-label="Open Command Palette"
          >
            <Icon name="search" size={13} />
            <span className="v-header__cmdk-label">Search</span>
            <kbd className="v-header__cmdk-kbd">{cmdkHint}</kbd>
          </button>
        )}

        {onToggleWatchlist && (
          <button
            type="button"
            className="v-header__watchlist-btn"
            onClick={onToggleWatchlist}
            title="Toggle NIFTY 50 Watchlist"
            aria-label="Toggle Watchlist"
          >
            <Icon name="activity" size={14} />
            <span className="v-header__watchlist-label">Watchlist</span>
          </button>
        )}

        {onToggleTheme && (
          <button
            type="button"
            className="v-header__theme-btn"
            onClick={onToggleTheme}
            title={theme === 'dark' ? 'Switch to Light mode' : 'Switch to Monochrome Dark mode'}
            aria-label={theme === 'dark' ? 'Switch to Light mode' : 'Switch to Monochrome Dark mode'}
          >
            <Icon name={theme === 'dark' ? 'sun' : 'moon'} size={14} />
          </button>
        )}

        {onToggleOperatorLock && (
          <button
            type="button"
            className={`v-header__auth-pill ${isOperatorUnlocked ? 'is-unlocked' : 'is-locked'}`}
            onClick={onToggleOperatorLock}
            title={
              isOperatorUnlocked
                ? 'Operator unlocked — click to lock to Read-Only mode'
                : 'Read-Only mode — click to unlock Operator controls'
            }
          >
            <Icon name={isOperatorUnlocked ? 'unlock' : 'lock'} size={12} />
            <span className="v-header__auth-label">
              {isOperatorUnlocked ? 'Operator' : 'Read-Only'}
            </span>
          </button>
        )}

        <div className="v-header__clock tnum" title="Indian Standard Time">
          <span className="v-header__clock-tz">IST</span> {sessionInfo.istTimeString}
        </div>

        <button
          type="button"
          className={`v-header__kill-btn ${killArmed ? 'is-armed' : ''}`}
          onClick={handleKillClick}
          title={killArmed ? 'Click to confirm immediate trading halt' : 'Halt trading operations'}
        >
          {killArmed ? 'Confirm Halt?' : 'Halt'}
        </button>
      </div>
    </header>
  );
}
