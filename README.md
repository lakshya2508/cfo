# ai.finance | Indian market analytics

A Next.js dashboard and FastAPI service for exploring price and volume data. The API calculates indicators from **synthetic market data**. Live exchange integration is pending.

[Indicator code](apps/api/app/analytics/indicators.py) · [API composition](apps/api/app/analytics/service.py) · [Regression tests](apps/api/tests/test_volume_baselines.py) · [Test runs](https://github.com/lakshya2508/cfo/actions/workflows/portfolio-checks.yml)

## Why does the same spike show up as 3.00× and 2.73×?

Imagine 20 sessions at 100 shares each, followed by one session at 300. Including the spike in its own baseline changes the result.

| Function | Window used for the mean | Calculation |
| --- | --- | --- |
| `relative_volume` | 20 preceding observations | 300 / 100 = **3.00×** |
| `volume_analysis` | 19 preceding observations and the current one | 300 / 110 = **2.73×** |

The first measure answers “How unusual is today compared with earlier sessions?” The second compares today with a moving average that already includes it. An unavailable or zero baseline returns `None`.

### Reproduce the example

From the repository root, use Python 3.12 or later. These six tests use only the standard library and the project’s indicator module.

```bash
cd apps/api
python -m unittest discover -s tests -p test_volume_baselines.py -v
```

The suite covers both windows, a moving baseline, zero volume, invalid observations and invalid periods. It runs independently of the database, web app and provider integrations.

## Data flow

```mermaid
flowchart TD
  A[Synthetic candles] --> B[FastAPI market service]
  B --> C[Indicator calculations]
  C --> D[Analytics response]
  D --> E[Next.js dashboard]
  D --> F[Evidence for explanations]
```

## Implementation status

Phases 0–10 are implemented at the documented level. Phase 7 has normalized research-provider contracts and source-checked evidence conversion; live integrations remain pending authorized provider selection and configuration. Phase 8 provides a Next.js financial terminal for dashboard, symbol pages, charts, AI queries, and evidence. Phase 9 adds scoped authentication, rate limits, token revocation, and audit events. Phase 10 adds OpenTelemetry spans, structured logs, Prometheus metrics, and alert rules. Phase 11 has provider onboarding and adapter-registration scaffolding; a licensed live adapter is pending vendor selection and authorization. Phase 12 has a hardened production Compose scaffold and deployment runbook; no production host or launch review has been completed. Current market data is synthetic development data, not a live exchange feed.

## Repository layout

```text
.
├── apps/
│   ├── api/             # FastAPI service
│   └── web/             # Next.js financial terminal
├── docs/
│   ├── architecture.md
│   ├── roadmap.md
│   ├── research-data-sources.md
│   ├── security.md
│   ├── provider-onboarding.md
│   └── production-deployment.md
├── infra/               # Local development infrastructure
├── .env.example
├── compose.yaml
└── compose.production.yaml
```

## Local development foundation

1. Copy `.env.example` to `.env` and adjust values if needed.
2. Start the app and local data services with `docker compose up -d --build`.
3. Stop them with `docker compose down`.

Compose starts the Next.js terminal on port 3000, FastAPI on port 8000, PostgreSQL, and Redis. The API exposes `/health/live` for process liveness and `/health/ready` for database/cache readiness. Market-data routes are backed by synthetic development fixtures and explicitly return `data_mode: simulated` with `source: mock-synthetic`. They are not live NSE/BSE data. Routes include `/market/symbols/{query}`, `/market/{symbol}/price`, `/market/{symbol}/ohlcv?limit=30`, `/market/{symbol}/analytics?limit=250`, `/market/{symbol}/evidence?limit=250`, and `/market/status/{exchange}`. Supported fixture symbols are TCS, INFY, RELIANCE, HDFCBANK, and SBIN. The mock provider is blocked when `APP_ENV=production`.

The analytics response is calculated in the API from OHLCV: SMA 20/50/100/200, EMA 20/50, RSI 14, MACD 12/26/9, ROC 12, ATR 14, Bollinger Bands 20/2, annualized 20-period historical volatility, 20-period volume average/ratio/relative volume, daily/weekly/monthly returns, and period drawdown/high/low distances. Unavailable warm-up windows return `null`. Returns and distances are percentages; ATR, averages, bands, and highs/lows use the same price units as the input. Relative volume compares current volume with the preceding 20 candles, excluding the current candle.

The evidence endpoint converts the current price and calculated indicators into validated, freshness-labeled evidence items. It ranks by source trust, freshness, and relevance. Simulated and untrusted-source items remain visible for development but are excluded from model use. Freshness thresholds and source trust mappings live in `apps/api/app/evidence/`.

The AI layer provides model-provider contracts, configurable task routing, versioned prompt management, structured response validation, evidence-reference and safety policy checks, and a permission-checked tool registry. There is no vendor adapter or model credential configured yet. With `MODEL_PROFILES_JSON=[]`, analysis remains unavailable rather than returning invented output. Profiles can be loaded from that environment setting after a real provider adapter is registered; each profile declares supported tasks, latency ceiling, cost, and reasoning score.

The Phase 6 `POST /analysis/query` endpoint detects supported intent, resolves one known fixture symbol, runs bounded market and analytics steps, and returns a request trace with timing, tool statuses, evidence IDs, errors, and a hashed query identifier. Compare requests and unresolved symbols are explicitly unsupported. Mock results remain simulated and are excluded from model grounding; the endpoint says live data is unavailable rather than implying fixture values are current exchange data. Movement requests show news, filing, and sector steps as unavailable until verified research providers are added. Raw query text and credentials are not written to the trace log.

The Phase 8 web app runs at `http://localhost:3000`. Run it locally with `cd apps/web`, `npm ci`, and `npm run dev`. It uses a same-origin server-side proxy to the API; configure `API_BASE_URL` (default `http://localhost:8000`). Or run `docker compose up --build` to start the API, web terminal, PostgreSQL, and Redis together. The terminal shows a simulated-data notice whenever the backend returns development fixtures; missing index and research feeds stay visibly unavailable.

Phase 9 protects analysis queries with configured users, scoped short-lived tokens, Redis rate limits/revocation, and structured security audit events. Follow [the security setup guide](docs/security.md) to create user hashes and set private deployment secrets. The dashboard's market-data reads remain public and read-only.

Phase 10 creates OpenTelemetry HTTP and analysis spans (optionally exported by setting `OTEL_EXPORTER_OTLP_ENDPOINT`), exposes aggregate service metrics at `/metrics`, and writes structured JSON request, audit, and query events to stdout. Production and staging must set `METRICS_BEARER_TOKEN`; Prometheus scrape and alert examples are in [the observability guide](docs/observability.md). Logs do not contain raw query text or credentials.

Phase 11 provides an adapter registry, provider selection guard, live/delayed/simulated data metadata, and an NSE Data & Analytics Stock-wise CM CSV SFTP adapter. It remains disabled until the subscription, entitlement and display rights, static IP allowlist, SSH credentials, verified host keys, and sample-file format are confirmed. This intraday product supplies only current-day data; longer charts and market status require separate sources. Complete the [provider onboarding record](docs/provider-onboarding.md) before enabling it.

Phase 12 adds [production deployment and recovery guidance](docs/production-deployment.md) and `compose.production.yaml`. It isolates API/data ports, binds the web terminal to loopback behind a TLS reverse proxy, runs application images as non-root users, and requires production secrets and a registered provider. Hosting, TLS, secret delivery, backup restoration, operational alerts, and launch approvals still need deployment-owner configuration and sign-off.

Phase 7 adds typed contracts for news, official filings, and sector-index performance. Records preserve provider, source name, source URL, publication/as-of timestamp, and retrieval timestamp. Evidence is admitted only over HTTPS from an allowlisted news or exchange domain; authorized-provider domains must be explicitly configured in the orchestrator. Stale and invalid records remain ineligible for model grounding. No live research adapter is configured, so news/filing requests report provider unavailability rather than returning invented records. NSE identifies corporate announcements and index data as products with subscription arrangements; production use must confirm current entitlements and permitted display/redistribution with each provider.

For local API development outside Docker, install the project with `python -m pip install -e ".[dev]"` from `apps/api`, then run `uvicorn app.main:app --reload` from that directory. The API expects PostgreSQL and Redis to be available at the URLs in `.env`.

## Product and safety position

ai.finance is intended to provide analytical and educational market insights. It is not represented as a SEBI-registered Investment Adviser and is not intended to provide personalized investment advice. Legal and regulatory review remains a launch requirement; a disclaimer alone does not establish compliance.

The product will avoid direct Buy/Sell/Hold recommendations, guaranteed-return claims, and unsupported assertions. Specific-asset analysis must display appropriate context and uncertainty.

## Development approach

Implement the milestones in [the development roadmap](docs/roadmap.md) incrementally. Inspect existing abstractions before adding features, validate each milestone, and document provider, freshness, and source assumptions. Real-time NSE/BSE data access is a licensing and provider-selection decision; production ingestion must use an appropriately authorized source rather than relying on scraping.
