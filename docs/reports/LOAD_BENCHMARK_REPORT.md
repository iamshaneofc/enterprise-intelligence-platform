# Phase 5 Local Load, Latency & Rate-Limit Benchmark Report

- **Date:** 2026-12-30
- **Methodology:** `scripts/load_benchmark.py` executing in-process FastAPI `TestClient` calls against an isolated 520-document / 520-chunk seeded SQLite database (`USE_FAKE_LLM=true`, `USE_FAKE_EMBEDDINGS=true`, `RERANKER_PROVIDER=local_lexical`). General IP middleware throttling was raised to `100000` only for the throughput matrix; the Public API Key burst test separately verified enforcement at `rate_limit_per_min=5`.
- **PostgreSQL + pgvector Note:** **Not executed locally** because the local Docker daemon (`dockerDesktopLinuxEngine`) was stopped at benchmark time. Only SQLite numbers are reported below; Postgres + pgvector production targets (`p95 <= 800ms`) remain an unverified hypothesis until benchmarked against live Postgres + pgvector + uvicorn workers.

## Test Hardware & Corpus

| Dimension | Measured Value |
|---|---|
| **OS** | `Windows-11-10.0.26200-SP0` |
| **CPU Cores** | 8 logical cores |
| **RAM** | 15.8 GB |
| **Python** | `3.14.2` |
| **Corpus Size** | 520 documents / 520 chunks |
| **DB Backend** | SQLite (single-process `TestClient`) |
| **Providers** | `FakeLLMClient` + `FakeEmbeddingProvider` + `local_lexical` reranker |

## Latency, Throughput & Error Matrix

| Workload | Concurrency | Requests | Errors | RPS | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `search` | 10 | 10 | 0 | 2.11 | 4523.47 | 4735.72 | 4735.72 |
| `chat_fake_llm` | 10 | 10 | 0 | 2.15 | 3201.78 | 4635.29 | 4635.29 |
| `visual_heatmap` | 10 | 10 | 0 | 2.33 | 4252.79 | 4286.85 | 4286.85 |
| `agent_1step` | 10 | 10 | 0 | 2.32 | 3417.00 | 4317.81 | 4317.81 |
| `search` | 50 | 50 | 2 | 2.23 | 16196.76 | 22358.22 | 22399.21 |
| `chat_fake_llm` | 50 | 50 | 23 | 3.95 | 7015.69 | 12095.30 | 12647.54 |
| `visual_heatmap` | 50 | 50 | 0 | 2.28 | 12997.19 | 21786.94 | 21817.77 |
| `agent_1step` | 10 (20 total) | 20 | 1 | 2.46 | 2703.04 | 7910.04 | 7910.04 |
| `search` | 100 | 100 | 27 | 2.98 | 21835.47 | 33313.56 | 33376.44 |
| `chat_fake_llm` | 100 | 100 | 43 | 3.93 | 12940.85 | 24438.49 | 25130.79 |
| `visual_heatmap` | 100 | 100 | 25 | 3.01 | 19588.29 | 32801.86 | 32962.54 |
| `agent_1step` | 10 (20 total) | 20 | 0 | 2.39 | 3096.06 | 7034.86 | 7940.46 |

## Rate-Limit Burst Verification
- **Public API Key (`rate_limit_per_min=5`, 12 sequential requests):** `HTTP 200: 5`, `HTTP 429: 7`.

## Observed Bottlenecks ("What Breaks First")
1. **SQLite Single-Writer Lock Contention:** Concurrent `chat` writes (persisting user/assistant messages, `LLMLog`, and `AuditLog`) suffered `sqlite3.OperationalError: database is locked` under 50–100 concurrent threads (`23/50` and `43/100` failures), whereas read-mostly `visual_heatmap` achieved `0/50` errors at 50 concurrency. Even at 50–100 concurrency on `search`, thread contention against SQLite sessions caused timeouts/lock failures.
2. **GIL / Single-Process Retrieval Loop:** Measuring through Python `ThreadPoolExecutor` + ASGI `TestClient` serializes Python/BM25/cosine scan over 520 chunks in one process (`~3–4s` p50 at 10 concurrency, scaling roughly linearly with concurrent queue depth).
3. **Production Remediation:** Run multiple async workers against PostgreSQL + pgvector (native MVCC + ANN index, eliminating SQLite file locking) and batch/async-queue `AuditLog` persistence, as documented in `docs/ops/SLO_AND_ERROR_BUDGET.md`.
