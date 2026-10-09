# Development roadmap

Each milestone should be inspected, implemented, validated, and documented before starting the next. No milestone should invent live market data. Milestones 0–9 are implemented at the documented level; live market and research integrations and model adapters still need authorized provider configuration.

| Milestone | Scope | Exit condition |
| --- | --- | --- |
| 0 | Architecture, repository foundation, documentation, local infrastructure configuration | Architecture and decisions documented; local service configuration reviewed |
| 1 | FastAPI foundation, PostgreSQL, Redis | **Implemented:** service configuration, logging, typed health schemas, and liveness/readiness endpoints are defined. Container startup awaits a Docker-enabled environment. |
| 2 | Market-data interfaces and explicitly labeled development provider | **Implemented:** symbol resolution, price, daily OHLCV, market status, and simulated provenance are exposed; production startup rejects the mock provider. |
| 3 | OHLCV models and deterministic indicators | **Implemented:** trend, momentum, volatility, volume, and return analytics are calculated in the API; insufficient history is represented as null and unit-tested. |
| 4 | Evidence and freshness engine | **Implemented:** common evidence schema, source trust mapping, type-specific freshness, citation/schema validation, model eligibility, deterministic ranking, and an inspectable market evidence endpoint. |
| 5 | Model router and grounded explanation contract | **Implemented:** provider protocol, profile routing, structured schemas, versioned prompt, evidence/citation policy, and bounded tool registry. No external provider adapter is configured; model calls remain unavailable until one is registered. |
| 6 | Query orchestration and trace | **Implemented:** deterministic intent and entity resolution, bounded market/analytics execution, safe unavailable states, evidence assembly, and hashed-query execution traces; API endpoint: `POST /analysis/query`. |
| 7 | Verified news, filings, sector context | **Contracts implemented; integrations pending:** normalized news, official filing, and sector-index schemas; HTTPS/domain source checks; freshness-aware evidence conversion; provider limitations surfaced. Connect an authorized/licensed provider before enabling live context. |
| 8 | Next.js financial terminal | **Implemented:** responsive dashboard, per-symbol route, daily-price chart, API-backed quote/indicators, AI query panel, evidence/trace cards, unavailable states, and explicit simulated-data labeling. |
| 9 | Authentication, authorization, security, audit | **Implemented:** configured PBKDF2 users, short-lived scoped HMAC tokens, logout revocation, Redis login/query limits, secret-safe audit events, security headers, and HttpOnly web sessions. MFA, SSO, account recovery, TLS operations, and a full identity directory remain deployment work. |
| 10 | Observability | **Implemented:** OpenTelemetry HTTP/query spans with optional OTLP export, structured JSON request/security-audit/query logs, Prometheus request/query/tool/model metrics, protected scrape endpoint for non-development environments, and API/provider-availability alert rules. Collector and external alert delivery are deployment configuration. |
| 11 | Authorized production market-data providers | **Integration scaffold implemented; provider-dependent work pending:** adapter registry and startup selection, explicit live/delayed/simulated metadata, exact-source trust mapping, and onboarding checklist. Vendor contract, entitlements, permitted use, credentials, adapter, and reconciliation checks still require organization input. |
| 12 | Production deployment | **Deployment scaffold implemented; launch pending:** a production Compose profile, non-root application images, internal-only data services, Redis authentication/persistence, loopback web binding, and deployment/recovery/launch checklist. Actual hosting, TLS, secrets manager, backups/restore drill, CI/image pinning, legal review, and on-call/alert ownership remain deployment-specific. |

## First end-to-end demonstration target

For a request such as “Why is TCS moving today?”, resolve the instrument, retrieve current authorized market data and verified context, calculate deterministic measures, validate freshness, and explain only supported evidence with timestamps and sources. If required live data is unavailable, state that it could not be fetched.

Regulatory/legal review and data-provider licensing are launch requirements, not implied outcomes of technical milestones.
