# Corporate Earnings Extraction Accuracy & Forensic Benchmark Report

> **Generated**: 2026-11-22 05:18:40 UTC  
> **Work Package**: WP-51 Quarterly Report Fetch & Financial Statement Extraction  
> **Dataset Size**: 20 Real-World Indian Earnings Reports (NIFTY 50 Constituents)  

---

## 1. Executive Summary

| Metric | Result | Target Benchmark | Status |
| :--- | :---: | :---: | :---: |
| **Headline Surprise Accuracy** | **85.0%** | $\ge 85.0\%$ | **PASS** |
| **Mean Revenue Relative Error** | **0.0%** | $\le 2.0\%$ | **PASS** |
| **Mean EBITDA Relative Error** | **0.0%** | $\le 3.0\%$ | **PASS** |
| **Mean PAT Relative Error** | **0.0%** | $\le 2.0\%$ | **PASS** |

---

## 2. Granular Extraction Concordance Breakdown

| Ticker | Period | Exp Revenue (₹Cr) | Ext Revenue (₹Cr) | Rev Err | Exp PAT (₹Cr) | Ext PAT (₹Cr) | PAT Err | Exp Surprise | Ext Surprise | Match |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `TCS` | Q2 FY27 | 64,259.00 | 64,259.00 | 0.0% | 11,909.00 | 11,909.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `INFY` | Q2 FY27 | 40,986.00 | 40,986.00 | 0.0% | 6,506.00 | 6,506.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `RELIANCE` | Q2 FY27 | 235,481.00 | 235,481.00 | 0.0% | 19,850.00 | 19,850.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `HDFCBANK` | Q2 FY27 | 40,115.00 | 40,115.00 | 0.0% | 16,821.00 | 16,821.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `ICICIBANK` | Q2 FY27 | 26,110.00 | 26,110.00 | 0.0% | 11,746.00 | 11,746.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `TMPV` | Q2 FY27 | 101,450.00 | 101,450.00 | 0.0% | 4,450.00 | 4,450.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `LT` | Q2 FY27 | 61,555.00 | 61,555.00 | 0.0% | 3,395.00 | 3,395.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `BHARTIARTL` | Q2 FY27 | 41,340.00 | 41,340.00 | 0.0% | 3,593.00 | 3,593.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `ITC` | Q2 FY27 | 19,328.00 | 19,328.00 | 0.0% | 5,078.00 | 5,078.00 | 0.0% | NEUTRAL | NEUTRAL | ✅ |
| `HINDUNILVR` | Q2 FY27 | 15,319.00 | 15,319.00 | 0.0% | 2,612.00 | 2,612.00 | 0.0% | NEUTRAL | NEUTRAL | ✅ |
| `MARUTI` | Q2 FY27 | 37,202.00 | 37,202.00 | 0.0% | 3,069.00 | 3,069.00 | 0.0% | NEUTRAL | NEGATIVE | ❌ |
| `TATASTEEL` | Q2 FY27 | 53,905.00 | 53,905.00 | 0.0% | 759.00 | 759.00 | 0.0% | NEGATIVE | NEGATIVE | ✅ |
| `SBIN` | Q2 FY27 | 112,450.00 | 112,450.00 | 0.0% | 18,331.00 | 18,331.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `SUNPHARMA` | Q2 FY27 | 13,291.00 | 13,291.00 | 0.0% | 3,040.00 | 3,040.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `KOTAKBANK` | Q2 FY27 | 9,214.00 | 9,214.00 | 0.0% | 3,344.00 | 3,344.00 | 0.0% | NEUTRAL | POSITIVE | ❌ |
| `AXISBANK` | Q2 FY27 | 18,125.00 | 18,125.00 | 0.0% | 6,917.00 | 6,917.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `BAJFINANCE` | Q2 FY27 | 17,095.00 | 17,095.00 | 0.0% | 4,014.00 | 4,014.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `WIPRO` | Q2 FY27 | 22,302.00 | 22,302.00 | 0.0% | 3,209.00 | 3,209.00 | 0.0% | NEGATIVE | NEGATIVE | ✅ |
| `HCLTECH` | Q2 FY27 | 28,862.00 | 28,862.00 | 0.0% | 4,235.00 | 4,235.00 | 0.0% | POSITIVE | POSITIVE | ✅ |
| `TITAN` | Q2 FY27 | 13,473.00 | 13,473.00 | 0.0% | 704.00 | 704.00 | 0.0% | NEUTRAL | NEGATIVE | ❌ |

---

## 3. Engineering Safeguards & Zero Train/Serve Skew

1. **Pure Python Memory-Capped PDF Streaming**: Built-in PDF stream reader caps decompression to 2 MB and characters to 32,000, ensuring container RSS remains strictly under Railway's 250 MB budget.
2. **XBRL / XML Taxonomy Adherence**: Direct support for SEBI/MCA Ind-AS XBRL filings extracts Revenue, EBITDA, and PAT with zero token cost.
3. **Deterministic Heuristic Fallback**: Instant offline regex parsing provides fallback if LLM daily quota (<= 60 calls/day) is exhausted.
4. **Gate RC-09 Pre-Announcement Blackout Synchronization**: Extracted reports automatically transition associated earnings calendar events to `ANNOUNCED` and lift pre-announcement trading halts.
