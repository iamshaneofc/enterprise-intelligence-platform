# SLOs, Error Budgets & Bottleneck Analysis

## 1. Service Level Objectives (Target Production Envelope)
| Flow | Target p50 | Target p95 | Availability / Error Budget (30d) | Measurement Mode |
| :--- | :--- | :--- | :--- | :--- |
| **Hybrid Search (`/search/filtered`)** | < 150 ms | < 450 ms | 99.9% (43.2 min/mo) | SQLite/pgvector + local lexical reranker |
| **Grounded RAG Chat (`/chat`, offline FakeLLM)** | < 200 ms | < 650 ms | 99.9% (43.2 min/mo) | Retrieval + Evidence Gate + Citation verification |
| **Grounded RAG Chat (Live LLM API)** | < 1,800 ms | < 4,500 ms | 99.5% (3.6 hr/mo) | External OpenAI/Anthropic RTT bound |
| **Visual Analytics (Heatmap / Radar / Matrix)** | < 250 ms | < 800 ms | 99.9% (43.2 min/mo) | ACL-filtered SQL aggregation |
| **Autonomous Agent Investigation** | < 3,000 ms | < 10,000 ms | 99.5% (3.6 hr/mo) | Multi-step bounded tool budget (`max_steps=5`) |

## 2. Error Budget & Alert Rules (Implemented in `OpsObservabilityService`)
- **Cost & Token Budget Alerts:** Warning at `80%` (`budget_warning`), critical at `100%` (`budget_exceeded`).
- **Latency SLO Breach Alert:** Triggers `latency_slo_breach` when observed or simulated `p95_latency_ms > p95_latency_threshold_ms`.
- **Error Budget Burn Alert:** Triggers `error_budget_burn` when pipeline error rate exceeds `5%`.
- **Quality Degradation Alert:** Triggers `quality_feedback_degradation` when `not_helpful` user feedback ratio exceeds `30%`.

## 3. What Breaks First Under Scale (Honest Bottleneck Analysis)
1. **SQLite In-Process Dense Vector Scan:** On SQLite, `VectorRepository.similarity_search()` scans chunks and runs NumPy dot products in Python memory. Above ~5,000–10,000 chunks, p95 search latency degrades linearly -> **Mitigation:** Cut over `DATABASE_URL` to PostgreSQL + `pgvector` IVFFlat/HNSW index (`c.embedding <=> query_vec`).
2. **Single-Worker Rate Limit State:** `RateLimitMiddleware` and `_PUBLIC_RATE_WINDOWS` store counters in process memory. Multi-worker Uvicorn / multi-pod deployments split counters per process -> **Mitigation:** Move counters to shared Redis before horizontal scaling >1 instance.
3. **Sync Ingestion Embedding Queue:** `IngestionQueueService` processes batches in SQLite transactions; high-volume PDF/OCR jobs should offload to dedicated Celery/SQS worker replicas in Phase 5+ production hosting.
4. **Live LLM Provider Rate Limits (429):** Single-region OpenAI/Anthropic tiers throttle under concurrent War Room spikes -> mitigated partially by `LLMFallbackRouter` failover circuit breaking.
