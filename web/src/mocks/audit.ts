export interface ConfigAuditRow {
  id: string;
  key: string;
  old_value: string;
  new_value: string;
  updated_by: string;
  updated_at: string;
  reason: string;
  confirmed_via_telegram: boolean;
}

export const mockConfigAuditTrail: ConfigAuditRow[] = [
  {
    id: 'aud_9912',
    key: 'risk.per_trade_risk_pct',
    old_value: '0.40',
    new_value: '0.50',
    updated_by: 'shaan',
    updated_at: '2026-11-06T09:14:02+05:30',
    reason: 'Raised initial risk cap following 4-week backtest stability review',
    confirmed_via_telegram: true,
  },
  {
    id: 'aud_9908',
    key: 'strategy.trend_breakout.volume_multiplier',
    old_value: '1.50',
    new_value: '1.80',
    updated_by: 'shaan',
    updated_at: '2026-11-05T14:30:15+05:30',
    reason: 'Filter false breakouts during choppy morning sessions',
    confirmed_via_telegram: false,
  },
  {
    id: 'aud_9895',
    key: 'strategy.mean_reversion.rsi_oversold',
    old_value: '30.00',
    new_value: '28.00',
    updated_by: 'utkrist',
    updated_at: '2026-11-04T16:10:00+05:30',
    reason: 'Stricter oversold threshold for higher conviction entries',
    confirmed_via_telegram: false,
  },
  {
    id: 'aud_9880',
    key: 'universe.sector_cap_pct',
    old_value: '25.00',
    new_value: '30.00',
    updated_by: 'shaan',
    updated_at: '2026-11-03T11:20:45+05:30',
    reason: 'Align sector cap with Master Plan Section 6 M8 defaults',
    confirmed_via_telegram: true,
  },
];

