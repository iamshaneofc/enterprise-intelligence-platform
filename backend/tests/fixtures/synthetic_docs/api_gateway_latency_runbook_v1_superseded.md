# Legacy Runbook v1 (SUPERSEDED): API Gateway Latency Thresholds

## Metadata
- Document Version: v1.0 (Superseded)
- Effective Date: 2024-09-01
- Status: SUPERSEDED by API Gateway High Latency and 504 Timeout Remediation v2.0 (2026-04-01)
- Service: Envoy API Gateway

## Legacy v1 Thresholds (Deprecated)
In the v1 runbook (2024-09-01), Envoy circuit breaking triggered at 1500ms upstream latency with `max_pending_requests: 50` and `max_requests: 512`.
Note: Version v1 thresholds (1500ms, 512 `max_requests`) are superseded by v2 canonical thresholds (4200ms Envoy circuit breaker, `max_requests: 1024`, `max_pending_requests: 100`).
