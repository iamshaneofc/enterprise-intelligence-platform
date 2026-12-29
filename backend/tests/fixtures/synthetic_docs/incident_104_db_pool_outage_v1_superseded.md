# Legacy DB Pool Spec v1 (SUPERSEDED): PostgreSQL Connection Pool Limits

## Metadata
- Document Version: v1.0 (Superseded)
- Effective Date: 2024-06-01
- Status: SUPERSEDED by Incident 104 Postmortem / v2.0 canonical baseline (2026-03-15)
- Service: Accounts & Billing Service

## Legacy v1 Thresholds (Deprecated)
In the v1 baseline specification (2024-06-01), the PostgreSQL connection pool `max_connections` was capped at 50 connections with a client connection acquisition timeout of 60s.
The `billing_ledger` table ran without a composite index.
Note: Version v1 thresholds (50 connections, 60s acquisition timeout) are superseded by v2 canonical configuration (400 `max_connections`, 5s acquisition timeout, 3s transaction context timeout).
