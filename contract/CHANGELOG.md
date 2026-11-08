# Contract Changelog

All notable changes to the Project Vantage OpenAPI contract will be documented in this file.
Contract changes follow semantic versioning and require approval from both Bot and Web owners.

## [v0.7.0] - 2026-11-07
### Added
- Backtest engine endpoints: `GET /api/v1/backtest/runs`, `GET /api/v1/backtest/runs/{id}`, and `POST /api/v1/backtest/run`
- Backtest data models: `BacktestSummary`, `BacktestDetail`, `BacktestEquityPoint`, `MonthlyReturn`, `MonteCarloBand`, `BacktestTrade`, `ParameterSensitivity`
- Support for 2-year NIFTY 50 simulations, underwater drawdown analysis, Monte Carlo 1,000-iteration confidence intervals, parameter sensitivity sweeps, and institutional performance gates (Sharpe > 1.5, Max Drawdown < 12%, Profit Factor > 1.8)

## [v0.6.0] - 2026-11-07
### Added
- Real-time Server-Sent Events stream endpoint: `GET /api/v1/stream`
- Streaming event models: `StreamTickEvent`, `StreamQuoteEvent`, `StreamPortfolioEvent`, `StreamHealthEvent`, `BotActivityLog`
- Live tick latency tracking, market session phase countdowns, and real-time portfolio telemetry

## [v0.5.0] - 2026-11-07
### Added
- Earnings calendar endpoint: `GET /api/v1/earnings/calendar`
- Earnings blackouts endpoint: `GET /api/v1/earnings/blackouts`
- Models: `EarningsEvent`, `EarningsStatus` (`UPCOMING`, `ANNOUNCED`, `BLACKOUT_ACTIVE`)
- Support for pre-announcement blackout windows (T-1 gate RC-09), consensus vs actual EPS, surprise %, and post-earnings stock move metrics

## [v0.4.0] - 2026-11-07
### Added
- AI-scored news endpoint: `GET /api/v1/news`
- Autonomous decision journal endpoint: `GET /api/v1/journal/decisions`
- Models: `NewsItem`, `DecisionJournalEntry`
- Enums for news source (`NSE`, `Reuters`, `Bloomberg`), sentiment label (`BULLISH`, `BEARISH`, `NEUTRAL`), materiality (`LOW`, `MEDIUM`, `HIGH`), event type (`EARNINGS`, `CONTRACT_WIN`, `REGULATORY`, `MACRO`), decision action (`ENTER_LONG`, `EXIT_SQUAREOFF`, `SKIP_ENTRY`), and risk gate result (`PASSED`, `BLOCKED`)

## [v0.3.0] - 2026-11-07
### Added
- Risk metrics endpoint: `GET /api/v1/risk/metrics`
- Models: `RiskMetricsResponse`, `RiskGateCheck`, `SectorExposure`
- Circuit breaker drawdown limits, portfolio leverage, beta, and safety gate schemas

## [v0.2.0] - 2026-11-07
### Added
- Orders endpoint: `GET /api/v1/orders`
- Order cancellation: `POST /api/v1/orders/{order_id}/cancel`
- Position square-off: `POST /api/v1/positions/{position_id}/squareoff`
- Closed trade history & realized PnL: `GET /api/v1/trades/history`
- Models: `Order`, `ClosedPosition`, `OrderStatus`, `OrderType`, `ExitReason`

## [v0.1.0] - 2026-11-07
### Added
- Initial Contract v0 OpenAPI 3.1 specification.
- Health endpoint: `GET /api/v1/health`
- System status & quotas: `GET /api/v1/system/status`
- Configuration schema and registry: `GET /api/v1/config/schema`, `GET /api/v1/config`
- Portfolio summary: `GET /api/v1/portfolio/summary` (money in integer paise, currency INR)
- Positions list: `GET /api/v1/positions` (prices as decimal strings)
- Standard ErrorResponse model with `code`, `message`, and `request_id`.

