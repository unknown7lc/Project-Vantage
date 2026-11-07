# Contract Changelog

All notable changes to the Project Vantage OpenAPI contract will be documented in this file.
Contract changes follow semantic versioning and require approval from both Bot and Web owners.

## [v0.1.0] - 2026-11-07
### Added
- Initial Contract v0 OpenAPI 3.1 specification.
- Health endpoint: `GET /api/v1/health`
- System status & quotas: `GET /api/v1/system/status`
- Configuration schema and registry: `GET /api/v1/config/schema`, `GET /api/v1/config`
- Portfolio summary: `GET /api/v1/portfolio/summary` (money in integer paise, currency INR)
- Positions list: `GET /api/v1/positions` (prices as decimal strings)
- Standard ErrorResponse model with `code`, `message`, and `request_id`.

