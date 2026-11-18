/**
 * Market session calculation and countdown utilities conforming to NSE trading rules:
 * - 09:00 - 09:15 IST: Pre-Open Order Matching
 * - 09:15 - 15:10 IST: Regular Intraday Trading
 * - 15:10 - 15:15 IST: Square-off Warning Window
 * - 15:15 - 15:30 IST: Mandatory Auto Square-off (Gate RC-06)
 * - 15:30 IST onwards: Session Closed
 */

export type MarketSessionPhase =
  | 'PRE_OPEN'
  | 'REGULAR_OPEN'
  | 'SQUARE_OFF_WARN'
  | 'SQUARE_OFF'
  | 'CLOSED'
  | 'WEEKEND';

export interface MarketSessionInfo {
  phase: MarketSessionPhase;
  phaseLabel: string;
  isTradingActive: boolean;
  isSquareOffActive: boolean;
  countdownLabel: string;
  istTimeString: string;
  stepIndex: number; // 0: Pre-open, 1: Regular, 2: Square-off, 3: Close
}

export function getMarketSessionInfo(): MarketSessionInfo {
  const now = new Date();
  const formatter = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Kolkata',
    hour12: false,
    hour: 'numeric',
    minute: 'numeric',
    second: 'numeric',
    weekday: 'short',
  });
  const parts = formatter.formatToParts(now);
  let hours = 0;
  let minutes = 0;
  let seconds = 0;
  let weekdayStr = '';
  for (const p of parts) {
    if (p.type === 'hour') hours = parseInt(p.value, 10);
    if (p.type === 'minute') minutes = parseInt(p.value, 10);
    if (p.type === 'second') seconds = parseInt(p.value, 10);
    if (p.type === 'weekday') weekdayStr = p.value;
  }

  const isWeekend = weekdayStr === 'Sat' || weekdayStr === 'Sun';
  const totalSeconds = hours * 3600 + minutes * 60 + seconds;
  const istTimeString = `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;

  const preOpenSec = 9 * 3600;                  // 09:00
  const regularOpenSec = 9 * 3600 + 15 * 60;    // 09:15
  const squareOffWarnSec = 15 * 3600 + 10 * 60; // 15:10
  const squareOffSec = 15 * 3600 + 15 * 60;     // 15:15
  const marketCloseSec = 15 * 3600 + 30 * 60;   // 15:30

  if (isWeekend) {
    return {
      phase: 'WEEKEND',
      phaseLabel: 'CLOSED (WEEKEND)',
      isTradingActive: false,
      isSquareOffActive: false,
      countdownLabel: 'Next session Mon 09:15 IST',
      istTimeString,
      stepIndex: 3,
    };
  }

  if (totalSeconds < preOpenSec) {
    const diffSec = preOpenSec - totalSeconds;
    const h = Math.floor(diffSec / 3600);
    const m = Math.floor((diffSec % 3600) / 60);
    return {
      phase: 'CLOSED',
      phaseLabel: 'PRE-SESSION',
      isTradingActive: false,
      isSquareOffActive: false,
      countdownLabel: `Opens in ${h > 0 ? `${h}h ` : ''}${m}m`,
      istTimeString,
      stepIndex: 0,
    };
  }

  if (totalSeconds >= preOpenSec && totalSeconds < regularOpenSec) {
    const diffSec = regularOpenSec - totalSeconds;
    const m = Math.floor(diffSec / 60);
    const s = diffSec % 60;
    return {
      phase: 'PRE_OPEN',
      phaseLabel: 'PRE-OPEN ORDER MATCH',
      isTradingActive: false,
      isSquareOffActive: false,
      countdownLabel: `Opens in ${m}m ${s}s`,
      istTimeString,
      stepIndex: 0,
    };
  }

  if (totalSeconds >= regularOpenSec && totalSeconds < squareOffWarnSec) {
    const diffSec = squareOffSec - totalSeconds;
    const h = Math.floor(diffSec / 3600);
    const m = Math.floor((diffSec % 3600) / 60);
    return {
      phase: 'REGULAR_OPEN',
      phaseLabel: 'REGULAR TRADING',
      isTradingActive: true,
      isSquareOffActive: false,
      countdownLabel: `${h > 0 ? `${h}h ` : ''}${m}m to Square-off`,
      istTimeString,
      stepIndex: 1,
    };
  }

  if (totalSeconds >= squareOffWarnSec && totalSeconds < squareOffSec) {
    const diffSec = squareOffSec - totalSeconds;
    const m = Math.floor(diffSec / 60);
    const s = diffSec % 60;
    return {
      phase: 'SQUARE_OFF_WARN',
      phaseLabel: 'SQUARE-OFF IMMINENT',
      isTradingActive: true,
      isSquareOffActive: false,
      countdownLabel: `Auto square-off in ${m}m ${s}s`,
      istTimeString,
      stepIndex: 1,
    };
  }

  if (totalSeconds >= squareOffSec && totalSeconds < marketCloseSec) {
    const diffSec = marketCloseSec - totalSeconds;
    const m = Math.floor(diffSec / 60);
    const s = diffSec % 60;
    return {
      phase: 'SQUARE_OFF',
      phaseLabel: 'MANDATORY SQUARE-OFF',
      isTradingActive: false,
      isSquareOffActive: true,
      countdownLabel: `Close in ${m}m ${s}s`,
      istTimeString,
      stepIndex: 2,
    };
  }

  return {
    phase: 'CLOSED',
    phaseLabel: 'MARKET CLOSED',
    isTradingActive: false,
    isSquareOffActive: false,
    countdownLabel: 'Next open 09:15 IST',
    istTimeString,
    stepIndex: 3,
  };
}

/** True during NSE active tick window (08:55–16:00 IST, Mon–Fri). */
export function isNseTickWindow(): boolean {
  const now = new Date();
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'Asia/Kolkata',
    hour12: false,
    hour: 'numeric',
    minute: 'numeric',
    weekday: 'short',
  }).formatToParts(now);

  let hours = 0;
  let minutes = 0;
  let weekdayStr = '';
  for (const p of parts) {
    if (p.type === 'hour') hours = parseInt(p.value, 10);
    if (p.type === 'minute') minutes = parseInt(p.value, 10);
    if (p.type === 'weekday') weekdayStr = p.value;
  }

  if (weekdayStr === 'Sat' || weekdayStr === 'Sun') return false;
  const totalMinutes = hours * 60 + minutes;
  return totalMinutes >= 8 * 60 + 55 && totalMinutes <= 16 * 60;
}

