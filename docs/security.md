# Phase 9 security controls

## Authentication and authorization

- Market data and health endpoints are read-only and public in this milestone.
- `POST /analysis/query` requires a valid bearer token with the `analysis:query` scope. The trace and structured query log include the authenticated user ID and a query hash, not the raw query.
- `POST /auth/token` exchanges a configured username/password for a signed HS256 token. Access tokens expire after 15 minutes by default (configurable up to one hour).
- `GET /auth/me` validates the session. `POST /auth/logout` revokes its token ID in Redis until token expiry.
- Users are configured in `AUTH_USERS_JSON`; this milestone does not include self-service signup, password reset, MFA, or a database-backed identity directory.

Generate a password hash from `apps/api` with:

```powershell
python -m app.auth.password_hash
```

Configure a 32-character-or-longer random `AUTH_JWT_SECRET` and a single-line JSON `AUTH_USERS_JSON`, for example:

Generate a signing secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and store it only in the private server environment.

```json
[{"username":"analyst","password_hash":"pbkdf2_sha256$310000$GENERATED_SALT$GENERATED_HEX_DIGEST","scopes":["analysis:query"]}]
```

Set these in the private server environment. When storing the JSON in a Compose `.env` file, use a single-quoted value so the `$` characters in the PBKDF2 string stay literal. Do not commit actual users, hashes, or signing secrets. Staging and production refuse to start without a sufficiently long signing secret and at least one configured user.

Rotating `AUTH_JWT_SECRET` invalidates every outstanding access token.

## Rate limits, revocation, and audit

- Login attempts have Redis fixed-window limits by source IP and normalized account name. Analysis has a per-user fixed-window limit. Defaults are 5 login attempts per minute and 60 analysis requests per minute.
- Authentication and rate-limit checks fail closed when Redis is unavailable. Rate-limit keys contain a SHA-256 identity digest, not the raw username or IP.
- Security audit events cover successful and denied login, analysis, and logout. They contain event, action, outcome, actor where authenticated, reason code, path, method, and request ID; they never contain passwords, tokens, signing keys, or raw query text.
- API and web responses include frame, content-sniffing, referrer, and permissions policy headers. Production deployment must terminate HTTPS and set secure cookies at the web tier.
- The Next.js web app keeps the access token in an HttpOnly, SameSite=Lax cookie and proxies it only to the protected analysis endpoint. The browser never receives the bearer token.

## Remaining deployment work

Configure TLS, secret-manager integration, backups, monitoring/alerting, and provider-specific authorization before launch. This implementation does not provide MFA, SSO, account recovery, or a full compliance audit system.
