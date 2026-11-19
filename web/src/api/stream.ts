import { useState, useEffect, useCallback, useRef } from 'react';
import { isNseTickWindow } from '../utils/session';
import type {
  StreamConnectionStatus,
  BotActivityLog,
  StreamTickEvent,
} from '../types/api';
import { mockActivityLogs } from '../mocks/fixtures';

const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:3000';
const IS_MOCK = API_BASE.includes('localhost') || API_BASE === 'mock';
let nextActivitySeq = 1;

export interface UseVantageStreamReturn {
  connectionStatus: StreamConnectionStatus;
  lastPulse: number;
  tickLatencyMs: number | undefined;
  tickCountToday: number;
  missedTicksToday: number;
  activities: BotActivityLog[];
  triggerManualTick: () => void;
}

export function useVantageStream(): UseVantageStreamReturn {
  const [connectionStatus, setConnectionStatus] = useState<StreamConnectionStatus>(
    IS_MOCK ? 'connected' : 'polling'
  );
  const [lastPulse, setLastPulse] = useState<number>(() => (IS_MOCK ? Date.now() : 0));
  const [tickLatencyMs, setTickLatencyMs] = useState<number | undefined>(
    IS_MOCK ? 1840 : undefined
  );
  const [tickCountToday, setTickCountToday] = useState<number>(IS_MOCK ? 184 : 0);
  const [missedTicksToday] = useState<number>(0);
  const [activities, setActivities] = useState<BotActivityLog[]>(IS_MOCK ? mockActivityLogs : []);

  const eventSourceRef = useRef<EventSource | null>(null);

  // Manual tick trigger for demo testing (mock mode only)
  const triggerManualTick = useCallback(() => {
    if (!IS_MOCK) return;
    const now = Date.now();
    const newLatency = Math.floor(1650 + Math.random() * 320);
    setLastPulse(now);
    setTickLatencyMs(newLatency);
    setTickCountToday((prev) => prev + 1);

    const tickActivity: BotActivityLog = {
      id: `act_${now}_${nextActivitySeq++}`,
      timestamp: new Date(now).toISOString(),
      type: 'TICK',
      message: `Minute tick #${tickCountToday + 1} processed in ${newLatency}ms. Evaluated 50 NIFTY instruments. Advisory lock released.`,
      level: 'INFO',
    };

    setActivities((prev) => [tickActivity, ...prev.slice(0, 19)]);
  }, [tickCountToday]);

  useEffect(() => {
    if (IS_MOCK) {
      // In mock/development mode, simulate live tick pulse every 4 seconds
      const interval = setInterval(() => {
        const now = Date.now();
        const latency = Math.floor(1720 + Math.random() * 260);
        setLastPulse(now);
        setTickLatencyMs(latency);
        setTickCountToday((c) => c + 1);

        // Occasionally inject realistic telemetry log
        if (Math.random() > 0.65) {
          const events: { type: BotActivityLog['type']; message: string; level: BotActivityLog['level'] }[] = [
            {
              type: 'TICK',
              message: `Routine minute tick verified. Market quote latency < 90s (Gate RC-07 passed).`,
              level: 'INFO',
            },
            {
              type: 'SIGNAL',
              message: `Donchian 20-bar breakout scanner refreshed. 2 candidates within 0.8% of breakout trigger.`,
              level: 'INFO',
            },
            {
              type: 'RISK_CHECK',
              message: `Continuous portfolio risk check: Gross leverage 0.26x <= 1.0x cap. Sector IT at 13.7% <= 30% cap.`,
              level: 'INFO',
            },
            {
              type: 'NEWS',
              message: `Real-time news wire scan: Polarity gauge steady at +0.31. No high-materiality shocks detected.`,
              level: 'INFO',
            },
          ];

          const picked = events[Math.floor(Math.random() * events.length)];
          const newAct: BotActivityLog = {
            id: `act_${now}_${nextActivitySeq++}`,
            timestamp: new Date(now).toISOString(),
            type: picked.type,
            message: picked.message,
            level: picked.level,
          };

          setActivities((prev) => [newAct, ...prev.slice(0, 19)]);
        }
      }, 4000);

      return () => clearInterval(interval);
    }

    // Live mode: connect to backend SSE endpoint /api/v1/stream only during NSE hours & visible tab
    let es: EventSource | null = null;

    const connectLive = () => {
      if (document.hidden || !isNseTickWindow()) {
        if (es) {
          es.close();
          es = null;
          eventSourceRef.current = null;
        }
        setConnectionStatus('polling');
        return;
      }
      if (es) return;

      try {
        const sseUrl = `${API_BASE}/api/v1/stream`;
        es = new EventSource(sseUrl);
        eventSourceRef.current = es;

        es.onopen = () => {
          setConnectionStatus('connected');
        };

        es.addEventListener('tick', (e: MessageEvent) => {
          try {
            const data: StreamTickEvent = JSON.parse(e.data);
            setLastPulse(Date.now());
            setTickLatencyMs(data.last_tick_latency_ms);
            setTickCountToday(data.tick_count_today);
          } catch {
            // ignore malformed tick payload
          }
        });

        es.addEventListener('activity', (e: MessageEvent) => {
          try {
            const data: BotActivityLog = JSON.parse(e.data);
            setActivities((prev) => [data, ...prev.slice(0, 19)]);
          } catch {
            // ignore malformed activity payload
          }
        });

        es.onerror = () => {
          if (es) {
            es.close();
            es = null;
            eventSourceRef.current = null;
          }
          setConnectionStatus('polling');
        };
      } catch {
        setConnectionStatus('polling');
      }
    };

    connectLive();
    document.addEventListener('visibilitychange', connectLive);
    const windowCheck = setInterval(connectLive, 60000);

    return () => {
      document.removeEventListener('visibilitychange', connectLive);
      clearInterval(windowCheck);
      es?.close();
    };
  }, []);

  return {
    connectionStatus,
    lastPulse,
    tickLatencyMs,
    tickCountToday,
    missedTicksToday,
    activities,
    triggerManualTick,
  };
}
