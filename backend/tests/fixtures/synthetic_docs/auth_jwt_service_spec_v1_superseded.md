# Legacy Spec v1 (SUPERSEDED): Authentication & JWT Lifecycle

## Metadata
- Document Version: v1.0 (Superseded)
- Effective Date: 2024-11-01
- Status: SUPERSEDED by Enterprise Authentication & JWT Token Service v2.0 (2026-02-20)
- Service: Enterprise Authentication Service

## Legacy v1 Controls (Deprecated)
Under v1 (2024-11-01), access token TTL was 72 hours (4320 minutes) and RSA key pairs were rotated every 180 days.
Note: Version v1 settings (72h access token TTL, 180-day rotation) are superseded by v2 canonical controls (24h / 1440m access token TTL, 90-day RSA 2048-bit key rotation, 30-day refresh tokens).
