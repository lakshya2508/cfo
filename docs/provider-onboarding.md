# Market-data provider onboarding

The provider boundary now includes an NSE Data & Analytics Stock-wise CM CSV adapter named `nse_stockwise`. It polls the subscribed SFTP product and exposes current-day quote data for configured symbols. No live adapter is enabled by default. Keep `MARKET_DATA_PROVIDER=mock` for local development until the subscription is active and its terms, feed format, timestamp semantics, and display rights are confirmed. Production startup rejects `mock` and rejects any provider that has not been registered in code.

## NSE stock-wise feed configuration

The adapter follows the [NSE real-time data subscription page](https://www.nseindia.com/static/market-data/real-time-data-subscription) and its [Stock-wise Product technical specification](https://nsearchives.nseindia.com//web/mediaattachment/2026-09/RealTime_Stock_Product_V1.5.pdf). NSE must provision the subscription, allowlist the deployment's public static IP, register its RSA public key, and provide the SFTP user and account details. The feed uses SFTP on port 7010 with primary and secondary endpoints. Password authentication is not used. Configure:

- `MARKET_DATA_PROVIDER=nse_stockwise`
- `NSE_STOCKWISE_USERNAME` from NSE Data & Analytics
- `NSE_STOCKWISE_PRIVATE_KEY_PATH` pointing to the protected client key file
- `NSE_STOCKWISE_KNOWN_HOSTS_PATH` pointing to a vendor-verified known-hosts file; host-key checking stays enabled
- `NSE_STOCKWISE_SYMBOLS` as a comma-separated list of symbols included in the subscription
- `NSE_STOCKWISE_POLL_SECONDS` and `NSE_STOCKWISE_MAX_AGE_SECONDS`
- `NSE_STOCKWISE_REMOTE_ROOT` only if NSE gives the account a directory prefix

Keep the client private key outside the repository and container image. The approved deployment secret manager should provide it at runtime. Obtain and verify host-key fingerprints through NSE's official support channel; do not disable host-key validation. The adapter expects daily `OUT/DDMMYYYY` directories and user-prefixed `USERID_DDMMYYYY_HHMMSS.csv` names. Confirm these details with the actual account before activation.

The stock-wise product is an intraday current-day feed. The API can provide a current price and one partial daily candle; it cannot provide chart history, 250-day indicator windows, or authoritative market-open/closed status. Those endpoints return unavailable data when no fresh quote exists, and market status always remains unavailable from this product. Add a separately licensed historical source for longer charts and analytics. Before enabling display, validate the CSV price scale, encoding, timestamp timezone, and record layout against a vendor sample file. The adapter fails closed on unexpected field widths and stale observations.

## Approval record required before enabling a source

Record each item in the deployment's provider register before enabling the adapter:

- Legal vendor name, product/API name, account owner, contract or subscription reference, and support contact.
- Confirmed NSE/BSE and instrument coverage, entitlements, supported endpoints, rate limits, and outage behavior.
- Permitted use for internal processing, user display, derived analytics, storage, caching, redistribution, and historical retention.
- Quote mode (real-time, delayed, or end-of-day), exchange timestamp semantics, timezone, adjustment policy, and expected update cadence.
- Commercial terms, required attribution, user-count limits, audit obligations, and contract renewal/termination date.
- API credential owner and secret-manager location. Credentials must not be added to this repository, Docker image, logs, or browser code.
- Reconciliation plan against an authoritative source, plus failure, stale-feed, and entitlement-expiry behavior.

## Adapter contract

New adapters implement `MarketDataProvider` in `apps/api/app/market_data/provider.py` and register a stable factory. The NSE adapter is already registered at API startup, but it is only instantiated when explicitly selected. Adapters normalize symbols to NSE/BSE-qualified `Instrument` values and return the existing typed price, OHLCV, and market-status responses. Every result carries an exact source name and timezone-aware exchange observation timestamp. Set both `Instrument.data_mode` and `MarketDataProvenance.data_mode` to `live`, `delayed`, or `simulated`; preserve the provider's quote timestamp instead of response-retrieval time.

An exact source name must also be explicitly mapped in `MARKET_DATA_SOURCE_TRUST_JSON`, for example `{"Approved Vendor Product":"authorized_provider"}` only after the approval record is complete. Unmapped sources remain `unknown` and cannot ground model output. Values are limited to `official_exchange` and `authorized_provider`. Delayed observations are capped at `RECENT` freshness even if their supplied timestamp is very recent. Simulated observations remain ineligible for grounding.

Before production enablement, check that stale and future timestamps fail closed, outages return safe unavailable responses, market holidays/session rules are correct for any source providing status, the licensed symbols match requests, and displayed attribution and delay labels meet the contract. Add adapter contract tests and provider reconciliation checks as part of that vendor-specific implementation.

## Current blocker

The application has a provider registry, strict startup selection, explicit source trust configuration, live/delayed metadata support, and a code adapter for NSE's stock-wise CSV product. Enabling it still requires the organization's NSE subscription and display/retention rights, provisioned static IP and SSH key, SFTP account details, runtime secret delivery, verified server fingerprints, and a real sample file to confirm parser assumptions. No provider has been represented here as licensed or approved.
