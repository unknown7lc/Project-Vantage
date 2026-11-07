import { useState, useEffect } from 'react';
import { Badge } from '../common/Badge';
import type { HealthResponse, SystemStatusResponse } from '../../types/api';
import './AppHeader.css';

interface AppHeaderProps {
  health?: HealthResponse;
  systemStatus?: SystemStatusResponse;
  onKillSwitch?: () => void;
}

export function AppHeader({ health, systemStatus, onKillSwitch }: AppHeaderProps) {
  const [istTime, setIstTime] = useState<string>('');
  const [killArmed, setKillArmed] = useState<boolean>(false);

  useEffect(() => {
    const updateTime = () => {
      const now = new Date();
      setIstTime(now.toLocaleTimeString('en-IN', { timeZone: 'Asia/Kolkata', hour12: false }));
    };
    updateTime();
    const interval = setInterval(updateTime, 1000);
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
  const latency = systemStatus?.last_tick_latency_ms;

  return (
    <header className="v-header">
      <div className="v-header__left">
        <span className="v-header__brand">Project Vantage</span>
        <Badge variant={isPaper ? 'paper' : 'live'}>
          {health?.mode || 'PAPER'} MODE
        </Badge>
      </div>

      <div className="v-header__center">
        <div className="v-header__heartbeat">
          <span className={`v-header__indicator ${isHealthy ? 'is-ok' : 'is-degraded'}`} />
          <span className="tnum">
            {latency ? `TICK LATENCY ${latency}ms` : 'TICK OK'}
          </span>
        </div>
        <div className="v-header__divider" />
        <div className="v-header__session">
          <span className="v-header__label">SESSION:</span>
          <span className="tnum uppercase">{health?.session || 'OPEN'}</span>
        </div>
      </div>

      <div className="v-header__right">
        <div className="v-header__clock tnum">
          <span className="v-header__clock-tz">IST</span> {istTime}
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

