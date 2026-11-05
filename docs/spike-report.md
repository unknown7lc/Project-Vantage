# WP-01 Spike Report (Section 14 checks)

Started: 2026-11-05 | Owner: Shaan | Branch: wp-01-spike
Rule: every row gets a measured number, a date, and a go/no-go. No secrets in this file.

Status key: todo | running | done
Verdict key: GO | NO-GO | GO with fallback

| # | Check | Status | Measured result | Verdict | Fallback chosen |
|---|-------|--------|-----------------|---------|-----------------|
| 1 | Render free behaviour (cold start under 90 s, hours match budget) | todo | | | |
| 2 | Cloudflare cron (98%+ of minutes fire over one market day) | todo | | | |
| 3 | Neon limits (reconnect under 3 s, auto-suspend) | todo | | | |
| 4 | Upstox API from Render IP (50 symbols/min, history depth, rate limits) | todo | | | |
| 5 | NSE/BSE endpoints from Render IP (no blocks for a full day) | todo | | | |
| 6 | News feeds (15-25 tested, at least 10 healthy) | todo | | | |
| 7 | LLM providers (95%+ valid JSON on 100 prompts, headroom for 60 calls/day) | todo | | | |
| 8 | Telegram webhook wake (reply within 90 s while asleep) | todo | | | |
| 9 | GitHub Actions schedule delay (30-min schedule for a week) | todo | | | |
| 10 | Fees (all rates with source and date) | todo | | | |
| 11 | NIFTY 50 constituents and adjustment data | todo | | | |
| 12 | Backtest intraday depth (1m, 5m, 15m) -> decides O-6 | todo | | | |
| 13 | Frontend hosting (Vercel and Cloudflare Pages previews) | todo | | | |
| 14 | Name availability ("Vantage" names) | todo | | | |
| 15 | Regulatory and Upstox live rules (one-page summary) | todo | | | |
| 16 | Render outbound IP (stable across restarts and days?) | todo | | | |
| 17 | Upstox token request flow with notifier webhook | todo | | | |
| 18 | Upstox sandbox and limits | todo | | | |
| 19 | Static IP options (Oracle/Google VM, ISP, proxy) -> input to O-7 | todo | | | |

## Decisions produced by this spike
- O-6 (intraday history depth): pending
- O-7 inputs (static IP): pending

## Notes per check
(add a short section per check as it is completed)
