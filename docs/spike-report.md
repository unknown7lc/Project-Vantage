# WP-01 Spike Report (Section 14 checks)

Started: 2026-11-05 | Owner: Shaan | Branch: wp-01-spike
Rule: every row gets a measured number, a date, and a go/no-go. No secrets in this file.

Status key: todo | running | done
Verdict key: GO | NO-GO | GO with fallback

| # | Check | Status | Measured result | Verdict | Fallback chosen |
|---|-------|--------|-----------------|---------|-----------------|
| 1 | Render free behaviour (cold start under 90 s, hours match budget) | done | 07 Nov: 20 s cold start. 08 Nov 04:25-08:40 UTC: 1 of 38 pings answered (hung after idle and plain Restart from 5 networks); 20:52 UTC woke once in 14.3 s. Repeat test 08 Nov 21:20 - 09 Nov 04:00 UTC (21 pings, every 20 min): 16 woke (76%), median 12.5 s, slow wakes 22.5 s, 45 s, 73 s; 5 never woke inside the 91 s retry budget (502); Render logs show no container start at those five times (platform side, not an app fault). Repeat test 2, new service (Singapore, built from main), 09 Nov 17:00 - 10 Nov 05:20 UTC (38 pings, every 20 min): 0 woke, all 502 on 6 attempts; Render logs show no container start after the first request (platform side). Hours budget not measured. | NO-GO | Render free rejected as bot host (O-9) |
| 2 | Cloudflare cron (98%+ of minutes fire over one market day) | running | Every-minute dry run fired 27 of 27 minutes; every 20-minute slot fired in all three host tests (10 of 10 on 08 Nov, 21 of 21, 38 of 38, 36 of 36). Full per-minute market-day test still to do on a weekday. | partial | |
| 3 | Neon limits (reconnect under 3 s, auto-suspend) | todo | | | |
| 4 | Upstox API from Render IP (50 symbols/min, history depth, rate limits) | todo | | | |
| 5 | NSE/BSE endpoints from Render IP (no blocks for a full day) | todo | | | |
| 6 | News feeds (15-25 tested, at least 10 healthy) | todo | | | |
| 7 | LLM providers (95%+ valid JSON on 100 prompts, headroom for 60 calls/day) | todo | | | |
| 8 | Telegram webhook wake (reply within 90 s while asleep) | todo | | | |
| 9 | GitHub Actions schedule delay (30-min schedule for a week) | running | Started 09 Nov 2026 via .github/workflows/spike-schedule.yml (merged to main, manual run green). Read after 16 Nov: delay per slot and missing slots. | | |
| 10 | Fees (all rates with source and date) | todo | | | |
| 11 | NIFTY 50 constituents and adjustment data | done | 09 Nov: current 50-name list from the niftyindices CSV; instrument key NSE_EQ|ISIN works for all 50 (1m session 375 candles each, 06 Nov). Daily history from 2022-01-03 for 49 names (1,202 days each), JIOFIN from 2023-08-21 (listing). Splits and bonuses look adjusted (Reliance bonus Oct 2024 smooth, no unadjusted splits seen). 18 names moved 12% or more in a day; 17 look like real market moves (not individually verified). One real data issue: TMPV -40.2% on 2025-10-14 = Tata Motors demerger, earlier history not demerger-adjusted. Dividend adjustment not tested. Historical constituents (survivorship) not obtained. | GO with fallback | TMPV: apply own demerger factor or exclude data before 2025-10-14; historical NIFTY 50 membership from NSE Indices archives in WP-81 |
| 12 | Backtest intraday depth (1m, 5m, 15m) -> decides O-6 | done | 09 Nov, RELIANCE only, Analytics Token, v3 historical-candle. 1m, 5m, 15m return full sessions (375 / 75 / 25 candles) on one sampled day per year back to 03 Jan 2022; 31 Dec 2021 and 08 Nov 2021 are empty, so history starts 2022-01-03. Per-request cap: 30 days OK (22 trading days), 45 days rejected (400 UDAPI1148 Invalid date range). Latency 0.15-0.46 s. Not yet checked: other 49 symbols, gaps between sampled days, corporate-action adjustment (check 11). | GO | Backfill in chunks of 30 days or less (WP-24) |
| 13 | Frontend hosting (Vercel and Cloudflare Pages previews) | todo | | | |
| 14 | Name availability ("Vantage" names) | todo | | | |
| 15 | Regulatory and Upstox live rules (one-page summary) | todo | | | |
| 16 | Render outbound IP (stable across restarts and days?) | todo | | | |
| 17 | Upstox token request flow with notifier webhook | todo | | | |
| 18 | Upstox sandbox and limits | todo | | | |
| 19 | Static IP options (Oracle/Google VM, ISP, proxy) -> input to O-7 | todo | | | |

## Decisions produced by this spike
- O-6 (intraday history depth): 1m, 5m and 15m candles are available free from 2022-01-03 (about 4.8 years), more than the 2-year backtest needs. Per-request cap is 30 days. RELIANCE only; other symbols and gaps to verify in WP-24.
- O-9 (bot host): Render free rejected (check 1 NO-GO). Railway free passed hello test 1 (10 Nov, 36 pings every 20 min, Serverless on, Singapore): 35 of 36 woke on the first attempt, median 1.4 s as seen by the Worker; 1 failure (429, no container start) at 14:40 UTC; cost $0.0025 per 12 h. PROVISIONAL (D-019): confirm with the overnight extension, a per-minute market-day run and checks 3, 4, 5, 8, 16 from Railway. Fallback: Vercel Hobby serverless.
- O-7 inputs (static IP): pending

## Notes per check
(add a short section per check as it is completed)


## Railway bot service checks, 16 Nov 2026 (checks 3, 4, 5, 8, 16)

Run from the Railway container (project-vantage-bot, Singapore) through a temporary signed probe endpoint, since removed; raw results were in scripts/_scratch/railway_probe.jsonl (gitignored).

| Check | Result | Verdict |
|---|---|---|
| 3 Neon reconnect | fresh connection after more than 5 minutes idle: 1,820, 600, 2,025 and 619 ms (4 samples, limit under 3,000 ms); warm 39-115 ms across 30 rounds | pass |
| 4 Upstox from the Railway IP | 4 off-hours rounds plus 30 per-minute rounds over 33 minutes during the market: 50 of 50 requests answered 200 every round, no 429, p95 32-108 ms; Friday 13 Nov history returned 18,750 candles (50 x 375) each time; the historical endpoint with today's date returns 0 candles, the intraday endpoint serves today's closed bars (bar visible 17-32 s after its minute closes, 80-200 ms per call, lag stable, no revisions seen) | pass |
| 5 NSE and BSE endpoints | nse marketStatus API, NSE archives EQUITY_L.csv and bseindia.com answered 200 in all 34 probes; www.nseindia.com answered 403 every time | pass, homepage blocked |
| 8 Telegram wake | /status in the shared group after the service had slept: reply in 4.7 s; the next in 1.55 s (limit 90 s) | pass |
| 16 Outbound IP | 152.55.188.86 in all 34 probes over two days, across an overnight sleep and a fresh container; not guaranteed by Railway | pass, with caveat |

Memory: RSS 96-101 MB throughout (target 250 MB or less). Cold start of the first signed tick: 2.0 s server side.