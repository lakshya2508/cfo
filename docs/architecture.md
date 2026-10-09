# ai.finance architecture

## Product invariant

The language model is an explanation layer, never the source of financial truth. Current market facts must come from retrieved evidence. Financial arithmetic and indicators must be computed by deterministic code. Every volatile data point must carry its value, source, observation timestamp, and freshness status.

## System context

```text
User
  │
  ▼
Next.js financial terminal (apps/web)
  │ HTTPS / JSON
  ▼
FastAPI gateway (apps/api)
  │
  ▼
Query orchestrator: intent, plan, trace
  ├── Market-data tools ── authorized NSE/BSE data provider(s)
  ├── Analytics engine ─── deterministic calculations
  └── Research tools ───── verified news, filings, corporate actions
             │
             ▼
Evidence engine: source quality, timestamps, freshness, validation
             │
             ▼
Model router: explanation grounded only in supplied evidence
             │
             ▼
Policy checks and structured response with sources and timestamps
```

PostgreSQL is the planned durable store for application records and normalized historical data. Redis is planned for short-lived caching, coordination, and rate limiting. Neither cache nor model memory may substitute for authoritative current data.

## Request lifecycle

1. Parse the request into an intent and resolve symbols to an exchange-qualified instrument.
2. Plan the required data and research retrievals.
3. Retrieve data from configured providers and retain provider, timestamp, and licensing metadata.
4. Validate schema, timestamp, source quality, and freshness. Missing or stale required live data must produce an explicit inability-to-fetch response, never an estimate.
5. Calculate requested indicators and comparisons deterministically.
6. Assemble a bounded evidence set containing only relevant validated facts and source references.
7. Ask the model to explain that evidence without adding unsupported values, events, or claims.
8. Check the response against financial-safety policy and return a structured answer with observations, calculations, interpretation, uncertainty, and sources.
9. Record an auditable trace of the request, tool calls, evidence identifiers, policy outcome, and response, subject to privacy and retention policy.

## Trust and policy boundaries

- Prioritize exchange/provider data and official corporate filings over secondary reporting; exclude social-media rumors.
- Keep calculations outside the LLM and test them independently in a later milestone.
- Do not generate direct Buy/Sell/Hold recommendations or guaranteed-return language.
- Clearly distinguish observed facts, calculated values, reported information, and interpretation.
- Do not claim SEBI registration or regulatory compliance without the required status and review.
- Treat data-provider licensing and permitted use as launch gates.

## Initial technology choices

- Web: Next.js with TypeScript.
- API: Python with FastAPI and Pydantic.
- Persistence: PostgreSQL.
- Cache/coordination: Redis.
- Local infrastructure: Docker Compose.
- AI: provider-neutral model router, added after evidence contracts and policies are defined.

The API foundation and local PostgreSQL/Redis Compose services are implemented. Provider integrations, deployment topology, authentication, and retention details remain open for their respective milestones.

The market-data contract and deterministic mock provider are implemented for local development. Mock responses identify `mock-synthetic` as the source and `simulated` as their data mode and freshness status. The provider does not model official instrument master data, exchange holidays, or a licensed feed. Startup rejects the mock provider in production.

The technical analytics engine uses pure deterministic functions, with no indicator arithmetic in the frontend or model. SMA uses a full rolling window; EMA is seeded by the first period SMA; RSI and ATR use Wilder smoothing; MACD uses EMA 12/26 and a 9-period signal; Bollinger Bands use population standard deviation with 2 deviations; historical volatility uses sample standard deviation of close-to-close returns, annualized by 252 sessions. Returns use 1, 5, and 21 observation lags. Any metric without enough observations returns `null` in the API response. Relative volume compares the current candle to the preceding 20-candle mean; the separate volume ratio divides by the rolling 20-candle mean including the current candle.

Evidence uses a common Pydantic `EvidenceItem` with source identity/type, citation, timestamp, relevance, metadata, validation state, model eligibility, and ranking score. Freshness policies are type-specific: current prices use seconds, OHLCV and technical metrics use shorter windows than filings, and news expires after a week. A five-second future-clock tolerance is allowed; naive or further-future timestamps are invalid. Validation requires citations for news, filings, and company fundamentals and rejects non-JSON values. Synthetic evidence is always `SIMULATED` and cannot ground the model. Unknown or user-generated sources fail the trust threshold. Ranking uses 40% source trust, 30% freshness, and 30% relevance; eligible validated items sort before excluded items. The market evidence endpoint exposes the current mock price and indicator bundle to make these decisions inspectable.

The AI boundary defines `generate`, `generate_structured`, `stream`, and `tool_call` on a provider protocol. Model profiles are loaded from `MODEL_PROFILES_JSON` and route by task capability, provider availability, latency budget, complexity, and cost. The analysis service revalidates and filters evidence, requires claim-level evidence IDs, rejects unknown references and prohibited recommendation language, and adds citations, timestamp, disclaimer, and model metadata in application code. No vendor adapter is included yet; without a registered, configured adapter the system cannot produce analysis. Tool calls are proposals only: the allowlisted registry checks tool name, arguments, permission, and output before execution.

## Initial repository boundaries

`apps/api` owns request orchestration and API contracts; `apps/web` owns presentation and user interaction. Domain packages for market data, analytics, research, evidence, model routing, and policy should be separated behind explicit interfaces as they are implemented. Provider-specific code must not leak into response rendering or model prompts.
