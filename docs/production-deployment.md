# Phase 12 production deployment and launch readiness

`compose.production.yaml` is a hardened single-host starting point, not a claim that the service has been deployed or passed a launch review. It requires an already registered authorized market-data adapter. It deliberately does not publish the API, PostgreSQL, or Redis ports; the web terminal binds to loopback by default for a host reverse proxy. Configure TLS, domain routing, and request-size/time limits at that proxy. For a containerized proxy, attach it only to the `frontend` network.

## Deployment prerequisites

Before rollout, complete the provider approval record in [provider onboarding](provider-onboarding.md), register and package the selected adapter, and configure exact source trust names. Set these deployment secrets through the host's secret manager/environment injection, not a repository file:

- `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`
- `REDIS_PASSWORD`
- `AUTH_JWT_SECRET` (unique random value, at least 32 characters)
- `AUTH_USERS_JSON` (at least one PBKDF2 password hash; protect the entire value because it contains `$`)
- `METRICS_BEARER_TOKEN` (different from the JWT/database/cache credentials)
- `MARKET_DATA_PROVIDER` (registered and authorized adapter name)
- `MARKET_DATA_SOURCE_TRUST_JSON` (exact approved source names only)

Use URL-safe hexadecimal values for database and Redis passwords because the Compose file builds their connection URLs. Generate secrets using the organization's approved secret manager. Keep TLS termination, certificate renewal, DNS, firewall/security group, and administrative access controls outside this Compose stack and verify them before routing public traffic.

## Rollout

1. Review the change and provider/contract approval; scan image dependencies and pin base image digests for a release.
2. Build and inspect the images. Inject production environment values without committing them.
3. Run `docker compose -f compose.production.yaml config` and confirm interpolation contains no empty credentials, local development defaults, or unexpected port bindings.
4. Start with `docker compose -f compose.production.yaml up -d --build`.
5. Confirm all four services are healthy, `/health/ready` reports Postgres and Redis healthy from an internal operator path, and the reverse proxy can reach the web service over HTTPS.
6. Verify the login flow, token revocation, rate limits, approved provider attribution, real/delayed-data labels, stale-feed behavior, `/metrics` authentication, and OTLP export if configured.
7. Check Prometheus rules and alert delivery, application logs, provider entitlements, and the active backup job. Keep the previous image tags and a rollback owner available.

Do not route public traffic until the launch checklist below is signed off. `MARKET_DATA_PROVIDER=mock` is rejected in production; an unregistered adapter also fails startup.

## Backups and recovery

PostgreSQL and Redis use persistent Docker volumes, but a volume is not a backup. Schedule encrypted, access-controlled off-host backups and retention according to the business-approved RPO/RTO. Example manual PostgreSQL backup from a trusted host:

```sh
umask 077
docker compose -f compose.production.yaml exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > ai-finance-$(date -u +%Y%m%dT%H%M%SZ).sql
```

Encrypt and upload the dump through the organization's backup tooling. Periodically restore it into an isolated environment and verify application connectivity and data integrity. Redis AOF persists revocation and rate-limit state across ordinary container restarts; include its volume in protected host-level backups if recovery objectives require revocation continuity. On recovery, restore volumes from known-good backups, rotate credentials if compromise is suspected, invalidate outstanding sessions by rotating the JWT secret, bring up dependencies, then API and web, and verify readiness before reopening traffic.

## Launch review checklist

- [ ] Authorized market-data contract, symbols, entitlements, delay, attribution, caching, and redistribution rights documented.
- [ ] Adapter contract, timestamps, stale/future data, provider outage, and source trust behavior reviewed.
- [ ] Legal/regulatory counsel approves product wording, disclaimers, and intended use; no SEBI adviser registration is implied.
- [ ] Privacy notice, data retention, access/export/deletion process, and incident contacts approved.
- [ ] Threat model and security review cover auth/session handling, secrets, dependencies/images, rate limits, TLS, firewall, and backups.
- [ ] Provider adapter, auth, API, and frontend integration suites pass in CI; no live-market claims are made from simulated fixtures.
- [ ] Backup restoration, credential rotation, session invalidation, rollback, and incident response are rehearsed.
- [ ] SLOs, RPO/RTO, on-call ownership, alert receivers, provider entitlement expiry, and maintenance windows are assigned.
- [ ] TLS, DNS, reverse proxy headers/limits, monitoring network access, secret delivery, and image digest pinning are verified on the chosen host.

Phase 12 remains pending until these deployment-specific controls are configured and reviewed by the operating organization.
