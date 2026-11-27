# Project Status

## Overview
AI Stock Trading API — Paper trading system for Korean and US stocks.

| Item | Value |
|------|-------|
| Starting capital | KRW 1,000,000 (paper) |
| Live trading | DISABLED |
| Primary broker | Toss Securities Open API |

---

## Milestones

| # | Milestone | Status | Notes |
|---|-----------|--------|-------|
| 1 | Project Foundation | ✅ COMPLETE | FastAPI app, all models, DB, risk stubs, tests |
| 2 | Toss Market Data Integration | ✅ COMPLETE | Full client, market data service, 20 tests |
| 3 | Strategy Modules | ✅ COMPLETE | Day/Swing/LongTerm strategies, 47 tests total |
| 4 | Risk Management | ✅ COMPLETE | Independent risk manager, 49 tests, 96 total |
| 5 | Backtesting | ✅ COMPLETE | Full engine, metrics, 26 tests, 122 total |
| 6 | Paper Trading Engine | ✅ COMPLETE | Full engine, fees/slippage, 29 tests, 151 total |
| 7 | AI Research Integration | ✅ COMPLETE | 3 AI providers, 29 tests, 180 total |
| 8 | Dashboard Integration | ✅ COMPLETE | Next.js 16, 5 pages, localhost:3000 |
| 9 | Cloud Deployment | ✅ COMPLETE | Docker prod stack, Nginx, CI/CD, VPS scripts |

---

## Milestone 1 — Project Foundation ✅

**Completed: 2026-11-25**

### What was built
- FastAPI application with lifespan management
- SQLAlchemy async database layer (SQLite default, PostgreSQL-ready)
- 11 database models: Asset, MarketData, Strategy, StrategyVersion, Portfolio, Position, Order, Execution, Trade, Backtest, RiskEvent, AIResearch, AuditLog
- All 12 API endpoints registered (stubs for future milestones)
- Risk manager skeleton with hard-coded limits
- Paper trading engine skeleton
- Backtesting engine skeleton
- Three strategy skeletons (day, swing, long-term)
- Toss Securities client stub
- AI provider base interface
- Alembic migration setup
- Docker + docker-compose files
- pytest suite with 6 passing tests
- `.env.example` with full documentation
- `start.ps1` one-command startup script
- `README.md` beginner setup guide

### Environment
- Python 3.15.2
- Node.js v24.15.0
- Docker: NOT installed (see README for install steps)
- PostgreSQL: NOT installed (using SQLite for local dev)

### How to start
```powershell
cd D:\ai-stock-trading
.\start.ps1
```

---

---

## Milestone 2 — Toss Market Data Integration ✅

**Completed: 2026-11-27**

### What was built
- Full `TossClient` with OAuth2 Client Credentials auth (auto-refresh, 24h token TTL)
- All market data endpoints implemented:
  - `GET /api/v1/prices` — current prices (up to 200 symbols)
  - `GET /api/v1/candles` — OHLCV (1m and 1d only — Toss limitation)
  - `GET /api/v1/orderbook` — bid/ask depth
  - `GET /api/v1/stocks` — stock info
  - `GET /api/v1/stocks/all` — full market listing (KOSPI, KOSDAQ, NYSE, NASDAQ, AMEX)
  - `GET /api/v1/exchange-rate` — USD/KRW
  - `GET /api/v1/market-calendar/KR` — KR market schedule
  - `GET /api/v1/accounts` and assets (read-only)
- Candle aggregation service: 1m candles → 5m, 15m, 1h, 4h via pandas resample
- In-memory price cache (10s TTL)
- Database persistence for candles (upsert)
- Market hours detection (KR and US)
- Asset sync from Toss to local DB
- New API endpoints: `GET /prices`, `GET /prices/candles`, `GET /prices/exchange-rate`, `GET /prices/orderbook`, `POST /assets/sync`
- Graceful degradation when API keys are missing
- 20 passing tests (14 new)

### Important API limitations discovered
- Toss candles: only `1m` and `1d` intervals (5m/15m/1h/4h are aggregated client-side)
- No official paper/sandbox trading environment — paper orders are simulated internally
- Real-time data via WebSocket (`wss://openapi-ws.tossinvest.com`) deferred to future milestone

---

## Milestone 9 — Cloud Deployment ✅

**Completed: 2026-11-27**

### What was built

**Docker production stack:**
- `Dockerfile` — rewritten as multi-stage (builder + python:3.13-slim runtime), non-root user, HEALTHCHECK, runs `alembic upgrade head` before starting uvicorn
- `dashboard/Dockerfile` — multi-stage Next.js build (node:20-alpine), standalone output mode, non-root user, HEALTHCHECK
- `docker-compose.prod.yml` — four services: `db` (PostgreSQL 16), `api` (FastAPI), `frontend` (Next.js), `nginx` (reverse proxy); no ports exposed except 80/443
- `nginx/conf.d/app.conf` — Nginx routes `/api/*` → FastAPI (strips prefix), `/` → Next.js, `/docs` → FastAPI docs

**Scripts:**
- `scripts/entrypoint.sh` — runs `alembic upgrade head` then starts uvicorn with `--workers 2`
- `scripts/setup-vps.sh` — bootstraps Ubuntu 22.04: installs Docker, Docker Compose, UFW firewall, certbot, clones repo
- `scripts/deploy.sh` — git pull → docker compose build → up -d → health poll → print URLs

**CI/CD:**
- `.github/workflows/ci.yml` — 4 jobs: `test` (pytest), `build-api`, `build-frontend`, `compose-smoke` (full stack health check in CI)

**Backend changes:**
- `app/config.py` — new `cors_origins: str` setting (comma-separated)
- `app/main.py` — CORS origins read from `settings.cors_origins` instead of hardcoded list
- `dashboard/next.config.ts` — `output: "standalone"` for Docker

### Architecture (production VPS)
```
VPS port 80/443
    └── Nginx
        ├── /api/*  → FastAPI :8000  (internal Docker network)
        └── /*      → Next.js :3000  (internal Docker network)

Internal Docker network:
    api        — FastAPI + uvicorn
    frontend   — Next.js standalone
    db         — PostgreSQL 16 (data in named volume, never exposed)
```

### How to deploy to a fresh VPS
```bash
# 1. On your VPS (Ubuntu 22.04), as root:
curl -fsSL https://raw.githubusercontent.com/you/repo/main/scripts/setup-vps.sh | bash

# 2. Configure environment:
cd /opt/ai-stock-trading
cp .env.example .env
nano .env   # set APP_SECRET_KEY, POSTGRES_PASSWORD, CORS_ORIGINS

# 3. Deploy:
./scripts/deploy.sh

# 4. Optional SSL (after DNS is pointing to VPS):
certbot --nginx -d yourdomain.com
```

### Environment variables for production
| Variable | Example | Notes |
|----------|---------|-------|
| `APP_SECRET_KEY` | `openssl rand -hex 32` | Required |
| `POSTGRES_PASSWORD` | strong password | Required |
| `DATABASE_URL` | `postgresql+asyncpg://...@db:5432/...` | Auto-set by compose |
| `CORS_ORIGINS` | `http://your-vps-ip,https://domain.com` | Required |
| `NEXT_PUBLIC_API_URL` | `/api` | Baked into frontend image |
| `APP_ENV` | `production` | Required |

---

## Milestone 8 — Dashboard Integration ✅

**Completed: 2026-11-27**

### What was built
- `dashboard/` — Next.js 16 app (TypeScript, Tailwind v4, App Router)
- **5 pages** with live polling via SWR (auto-refresh every 3–5s):
  - `/` — Overview: portfolio value, cash, P&L, positions + orders tables, start/stop engine, emergency stop
  - `/paper` — Paper Trading: place orders, close positions, run strategies, full positions table
  - `/risk` — Risk: live loss limit progress bars, emergency stop / reset, hard limits table, risk events log
  - `/backtests` — Backtests: run form, sample candle generator (300 bars with periodic dips), equity curve chart (Recharts), trade list, history
  - `/ai` — AI Research: provider status cards, tabbed interface (Analyze / News / Strategy), result panel, research history
- **Components**:
  - `Sidebar.tsx` — sticky nav with active-link highlighting
  - Shared `.input` and `.btn-primary` CSS utility classes
- **API client** (`src/lib/api.ts`) — typed wrappers for all backend endpoints
- **TypeScript types** (`src/lib/types.ts`) — matching all API responses

### Tech stack
- Next.js 16.4.6 + React 19 + TypeScript
- Tailwind CSS v4 (`@import "tailwindcss"`)
- SWR for client-side data fetching
- Recharts for equity curve visualisation
- Lucide React for icons

### How to start
```powershell
cd D:\ai-stock-trading\dashboard
npm run dev
# Dashboard: http://localhost:3000
# Backend must be running at http://localhost:8000
```

### Notes
- npm cache moved to `D:\npm-cache` (C drive was full)
- Build output: `npm run build` — 0 errors, 0 TS errors
- CORS already configured in backend for `http://localhost:3000`

---

## Milestone 7 — AI Research Integration ✅

**Completed: 2026-11-27**

### What was built
- `app/ai/providers/base.py` — `BaseAIProvider` ABC with shared prompt builders:
  - `analyze_market(symbol, context)` — builds structured market analysis prompt
  - `summarize_news(symbol, news_items)` — builds news summarization prompt (short-circuits on empty list)
  - `evaluate_strategy(strategy_type, performance_data)` — builds strategy evaluation prompt
  - All return `tuple[str, int, int]` — `(text, prompt_tokens, completion_tokens)`
- `app/ai/providers/openai_provider.py` — OpenAI `gpt-4o-mini` via httpx (Bearer auth)
- `app/ai/providers/gemini_provider.py` — Google `gemini-1.5-flash` via httpx (API key in URL)
- `app/ai/providers/claude_provider.py` — Anthropic `claude-haiku-4-5-20251001` via httpx (`x-api-key` header)
- `app/ai/registry.py` — Provider registry:
  - Ordered fall-through: Claude → OpenAI → Gemini
  - Respects `AI_DEFAULT_PROVIDER` setting
  - `get_provider(name=None)` — explicit name or first available
  - `list_providers()` — returns name, model, is_available, is_default for all three
- `app/api/ai_research.py` — 6 endpoints:
  - `GET /ai/providers` — list all providers + availability
  - `POST /ai/analyze` — market analysis (graceful if no provider)
  - `POST /ai/summarize-news` — news summarization
  - `POST /ai/evaluate-strategy` — strategy evaluation
  - `GET /ai/research` — 20 most recent AIResearch records
  - `GET /ai/research/{id}` — full record with result text
- `tests/test_ai_research.py` — 29 tests with `MockAIProvider` (no real API calls):
  - Provider availability / key checks for all three providers
  - Graceful degradation (no key → returns message, not exception)
  - Prompt builders (analyze_market, summarize_news, evaluate_strategy)
  - Registry routing (by name, by default, no provider, unknown name)
  - All 6 API endpoints (with mock + without provider)
  - HTTP error simulation via `httpx.AsyncClient.post` AsyncMock
- 180 total passing tests (no regressions)

### Graceful degradation
- All endpoints return `200` with `"result": "<message>"` when no AI key is set
- No endpoint raises an unhandled exception due to missing configuration
- AI outputs are advisory only — cannot place orders or override risk manager

### Security guarantees preserved
- AI providers are strictly read-only — no method can call paper engine or risk manager
- No API keys are exposed in responses
- `research_id` links results to persisted `AIResearch` records for auditability

---

## Milestone 6 — Paper Trading Engine ✅

**Completed: 2026-11-27**

### What was built
- `app/paper/engine.py` — Full `PaperTradingEngine`:
  - `initialize_portfolio(db)` — find or create the KRW 1,000,000 paper portfolio
  - `submit_order(...)` — full order pipeline: risk gate → fill price (slippage) → fee calc → allocation check → cash check → persist Order / Execution / Position / Trade
  - `close_position(symbol, price, db)` — force-close all open quantity
  - `get_status(db)` — full snapshot: cash, positions (unrealised P&L), recent orders, daily/weekly P&L
- **Fee schedule** (simulated):
  - KR buy: 0.015% | KR sell: 0.015% + 0.25% transaction tax | US: commission-free
  - Slippage: 0.03% per side (both markets)
- **Per-strategy capital allocation** enforced: day 20%, swing 30%, longterm 30%, cash reserve 20%
- **Risk gate**: every order validated by `risk_manager.validate_order()` before execution
- **Trade records**: round-trip tracking — buy opens a Trade row, sell closes it with exit_price and realized_pnl
- `app/api/paper.py` — 6 endpoints:
  - `POST /paper/start` — initialise portfolio
  - `POST /paper/stop` — stop engine flag
  - `GET /paper/status` — full snapshot
  - `POST /paper/order` — manual market or limit order
  - `POST /paper/close/{symbol}` — force-close a position
  - `POST /paper/run-strategies` — analyse watchlist and auto-submit actionable signals
- `tests/test_paper.py` — 29 new tests covering all order types, risk gates, fees, allocation limits, force-close, status, and all API endpoints
- 151 total passing tests (no regressions)

### Security guarantees preserved
- `submit_order` calls `risk_manager.validate_order()` unconditionally
- No path to real broker execution (no Toss API calls in paper engine)
- Real-money guard (`toss_real_money_enabled = False`) enforced by risk manager on every call

---

## Milestone 5 — Backtesting ✅

**Completed: 2026-11-27**

### What was built
- `app/backtesting/metrics.py` — standalone metric functions:
  - `max_drawdown_pct(equity_curve)` — peak-to-trough drawdown %
  - `sharpe_ratio(equity_curve, periods_per_year)` — annualised Sharpe (risk-free = 0)
  - `sortino_ratio(equity_curve, periods_per_year)` — annualised Sortino (downside only)
- `app/backtesting/engine.py` — full `BacktestEngine` with no-look-ahead guarantee:
  - Bar-by-bar iteration: strategy sees `candles[0:i+1]` only at bar `i`
  - End-of-bar fills (strategy signal → fill at bar's close)
  - Stop-loss check runs before signal analysis (uses bar's low)
  - Proper capital accounting (cash + unrealised P&L tracked separately)
  - Fixed-fractional position sizing via `risk_manager.calculate_position_size()`
  - Commission per leg (configurable, default 0)
  - Force-closes any open position at the last bar
  - Returns `BacktestResult` with: total return, win rate, profit factor, max drawdown, Sharpe, Sortino, per-trade breakdown, full equity curve
- `app/api/backtests.py` — three endpoints:
  - `POST /backtests/run` — run synchronously with inline candles, persist to DB
  - `GET /backtests` — list 20 most recent (summary)
  - `GET /backtests/{id}` — full detail with trade list and equity curve
- `tests/test_backtesting.py` — 26 new tests covering metric correctness, engine behaviour (stop-loss, commission, reversed-data look-ahead check), and all 3 API endpoints
- 122 total passing tests (no regressions)

### Notes
- Backtests are run synchronously (no job queue needed for paper-scale candle sets)
- All three strategies (day, swing, longterm) supported via `strategy_type` parameter
- Minimum candles requirement enforced: day ≥ 51, swing ≥ 221, longterm ≥ 251

---

## Milestone 4 — Risk Management ✅

**Completed: 2026-11-27**

### What was built
- `app/risk/state.py` — In-memory `RiskState` singleton (emergency stop, daily/weekly P&L, recent orders ring buffer)
- `app/risk/manager.py` — Full `RiskManager` with 10-step pre-order validation pipeline:
  1. Emergency stop gate
  2. Paper mode guard (toss_real_money_enabled always blocked)
  3. Leverage / margin disabled (hard-coded)
  4. Market hours check (KR 09:00–15:30 KST, US 09:30–16:00 EST)
  5. Cash balance vs. required position size
  6. Duplicate order detection (60s cooldown per symbol+side+strategy)
  7. Daily loss limit (1.5% of capital)
  8. Weekly loss limit (4% of capital)
  9. Data freshness check (stale after 300s)
  10. Fixed-fractional position sizing (0.5% risk per trade)
- `app/api/risk.py` — Enhanced `GET /risk` + new `POST /risk/emergency-stop` + `POST /risk/emergency-stop/reset`
- `tests/test_risk.py` — 49 new tests (all passing), covering every check individually and the full pipeline
- 96 total passing tests (no regressions)

### Security guarantees preserved
- `toss_real_money_enabled = False` enforced at every order validation
- `paper_trading_enabled = True` required; real-money execution is an unconditional block
- No strategy or AI model can call `risk_manager` internals — all checks run in the pipeline
- Emergency stop persists to DB and blocks synchronously before any other check

---

## Next Step: Milestone 3 — Strategy Modules

**To activate Toss API (optional for strategies, required for live prices):**
1. Register at https://developers.tossinvest.com
2. Create an app → copy App Key + App Secret
3. Add to `D:\ai-stock-trading\.env`:
   ```
   TOSS_APP_KEY=your_key_here
   TOSS_APP_SECRET=your_secret_here
   ```
