# Research data source contract

Phase 7 adds normalized interfaces for news, exchange filings, and sector index observations. It does not bundle a live feed or fabricate sample records.

## Record requirements

- News records carry the article publisher, an HTTPS source URL, publication time, retrieval time, provider name, and the related symbol.
- Filing records carry the same provenance plus a filing category. The source must be on an NSE or BSE domain.
- Sector records carry the index identifier, change percentage, as-of time, retrieval time, provider, and source URL. Sector data requires an exchange domain or an explicitly configured authorized-provider domain.
- Naive timestamps are rejected. Evidence freshness is evaluated from publication/as-of time, while retrieval time remains available for audit.
- Evidence URLs are restricted to HTTPS and an allowlist. News domains are centrally listed in `app/research/service.py`; custom authorized-provider domains are passed as trusted deployment configuration when constructing `QueryOrchestrator`.
- Social posts, rumors, and unknown domains are not accepted as verified evidence.

## Provider availability and licensing

No research provider is configured in the development app. Requests therefore return `status: unavailable` and explain that no authorized provider is configured. The integration must implement `ResearchProvider` and preserve original source metadata. It should also enforce each vendor's rate, caching, attribution, display, and redistribution rules.

The [NSE corporate filings page](https://www.nseindia.com/companies-listing/corporate-filings-application?id=equity) publishes exchange announcement information. NSE describes its [corporate announcement data](https://www.nseindia.com/static/market-data/corporate-data-subscription) as a subscription product. NSE Indices likewise describes [index data subscription](https://www.nseindia.com/static/nse-indices/index-data-subscription). Public visibility does not establish a right to automated collection, commercial display, or redistribution; confirm current terms and entitlements before connecting a production adapter.

No paid news publisher or licensed news API was selected for this milestone. The provider boundary is intentionally vendor-neutral.
