import { useState, useEffect } from 'react';
import { Badge } from '../common/Badge';
import { Icon } from '../common/Icon';
import { getMarketSessionInfo, type MarketSessionInfo } from '../../utils/session';
import type { HealthResponse, SystemStatusResponse, StreamConnectionStatus } from '../../types/api';
import './AppHeader.css';

interface AppHeaderProps {
  health?: HealthResponse;
  systemStatus?: SystemStatusResponse;
  onKillSwitch?: () => void;
  onToggleWatchlist?: () => void;
  onToggleMobileNav?: () => void;
  isMobileNavOpen?: boolean;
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
  connectionStatus = 'connected',
  lastPulse,
  tickLatencyMs,
}: AppHeaderProps) {
  const [sessionInfo, setSessionInfo] = useState<MarketSessionInfo>(getMarketSessionInfo);
  const [killArmed, setKillArmed] = useState<boolean>(false);

  useEffect(() => {
    const interval = setInterval(() => {
      setSessionInfo(getMarketSessionInfo());
    }, 1000);
    return () => clearInterval(interval);
  }, []);

  const handleKillClick = () => {
    if (!killArmed) {
      setKillArmed(true);
      setTimeout(() => setKillArmed(false), 5000); // Disarm after 5 seconds if not confirmed
    } else {
      setKillArmed(false);
      onKillSwitch?.();
    }
  };

  const isPaper = (health?.mode || 'PAPER') === 'PAPER';
  const isHealthy = health?.status === 'ok';
  const latency = tickLatencyMs ?? systemStatus?.last_tick_latency_ms ?? 1840;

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
        <span className="v-header__brand">Project Vantage</span>
        <Badge variant={isPaper ? 'paper' : 'live'}>
          {health?.mode || 'PAPER'} MODE
        </Badge>
        <div
          className={`v-header__sse-pill status-${connectionStatus}`}
          title={`SSE Streaming Channel: ${connectionStatus.toUpperCase()}`}
        >
          <span className="v-header__sse-dot" />
          <span>{connectionStatus === 'connected' ? 'LIVE' : connectionStatus === 'polling' ? 'POLL' : 'SYNC'}</span>
        </div>
      </div>

      <div className="v-header__center">
        <div className="v-header__heartbeat" title="Cloudflare Worker Minute Tick Pipeline · 99.8% on-time">
          <span
            key={lastPulse ?? 'init'}
            className={`v-header__indicator ${isHealthy ? 'is-ok' : 'is-degraded'} is-pulsing`}
          />
          <span className="tnum">TICK {latency}ms</span>
        </div>

        <div className="v-header__divider" />

        <div className="v-header__session" title="NSE Trading Session IST">
          <span className="v-header__label">SESSION:</span>
          <span className={`v-header__session-status tnum ${sessionInfo.isTradingActive ? 'is-active' : ''}`}>
            {sessionInfo.phaseLabel}
          </span>
          <span className="v-header__session-countdown tnum">
            ({sessionInfo.countdownLabel})
          </span>
        </div>
      </div>

      <div className="v-header__right">
        {onToggleWatchlist && (
          <button
            type="button"
            className="v-header__watchlist-btn"
            onClick={onToggleWatchlist}
            title="Toggle NIFTY 50 Watchlist"
          >
            WATCHLIST
          </button>
        )}

        <div className="v-header__clock tnum">
          <span className="v-header__clock-tz">IST</span> {sessionInfo.istTimeString}
        </div>

        <button
          type="button"
          className={`v-header__kill-btn ${killArmed ? 'is-armed' : ''}`}
          onClick={handleKillClick}
          title={killArmed ? 'Click to confirm immediate trading halt' : 'Halt trading operations'}
        >
          {killArmed ? 'CONFIRM HALT?' : 'EMERGENCY HALT'}
        </button>
      </div>
    </header>
  );
}
