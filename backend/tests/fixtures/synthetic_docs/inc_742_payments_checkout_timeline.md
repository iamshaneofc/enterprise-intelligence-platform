# INC-742 Multi-Service Postmortem: Payments Checkout & Envoy Cascade

## Metadata
- Incident ID: INC-742
- Version: 2.0 (Canonical)
- Effective Date: 2026-10-18
- Service: payments-api, envoy-gateway
- Severity: SEV-1
- Owner: sre-payments

## Cross-Service Synthesis & Remediation Summary
During Incident 742, checkout latency spiked across `payments-api` and `envoy-gateway` due to saturated database connection pools and upstream queue backups.
Remediation combined PostgreSQL pool hardening (lowering acquisition timeout to 5s, enforcing 3s transaction timeouts, and creating the `billing_ledger (account_id, settlement_status)` composite index) with Envoy circuit breaking at 4200ms, token-bucket rate limiting, and `kubectl rollout restart deployment/<degraded-service> -n production`.
Authentication remained healthy because JWT verification used cached JWKS public keys at `/.well-known/jwks.json` with RS256 2048-bit signatures, while session revocations stayed isolated in Redis.

## Chronological Incident Timeline
- 09:05 UTC — Trigger: Unindexed `billing_ledger` batch scan saturated PostgreSQL connections (owner: sre-payments).
- 09:12 UTC — Detection: P95 latency exceeded 2400ms and Envoy 504 alerts fired via `/stats/prometheus` (owner: oncall-lead).
- 09:55 UTC — Escalation: Connection pool reached 200/200 active connections and traffic spilled across `accounts-svc` (owner: oncall-lead).
- 10:08 UTC — Mitigation: Terminated blocked transactions with `pg_terminate_backend()`, set `pool_timeout` to 5s, scaled `max_connections` to 400, and enabled Envoy circuit breakers (owner: sre-payments).
- 10:22 UTC — Resolution: All `upstream_rq_time` metrics returned below the < 150ms baseline (owner: oncall-lead).
