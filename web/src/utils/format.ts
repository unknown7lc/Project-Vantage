/**
 * Currency and numerical formatting utilities conforming to Project Vantage standards:
 * - Integer paise to formatted INR (₹)
 * - Accessible PnL rendering (+ / - sign, ▲ / ▼ arrows, color, tabular nums)
 */

export function paiseToInr(paise: number): string {
  const inr = paise / 100;
  return new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(inr);
}

export function formatPnl(paise: number, pct: number): {
  text: string;
  arrow: string;
  sign: string;
  isPositive: boolean;
  isNegative: boolean;
  className: string;
} {
  const isPositive = paise > 0;
  const isNegative = paise < 0;
  const absPaise = Math.abs(paise);
  const absPct = Math.abs(pct);

  const formattedAmount = paiseToInr(absPaise);
  const arrow = isPositive ? '▲' : isNegative ? '▼' : '•';
  const sign = isPositive ? '+' : isNegative ? '-' : '';

  return {
    text: `${sign}${formattedAmount} (${sign}${absPct.toFixed(2)}%)`,
    arrow,
    sign,
    isPositive,
    isNegative,
    className: isPositive ? 'gain' : isNegative ? 'loss' : 'neutral',
  };
}

