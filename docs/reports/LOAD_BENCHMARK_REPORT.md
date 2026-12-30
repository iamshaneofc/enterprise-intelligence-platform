# Phase 5 Local Load, Latency & Rate-Limit Benchmark Report (Before & After Optimization)

- **Date:** 2026-12-30
- **Methodology:** `scripts/load_benchmark.py` executing in-process FastAPI `TestClient` calls against an isolated 520-document / 520-chunk seeded SQLite database (`USE_FAKE_LLM=true`, `USE_FAKE_EMBEDDINGS=true`, `RERANKER_PROVIDER=local_lexical`). General IP middleware throttling was raised to `100000` only for the concurrency matrix; the Public API Key burst test separately verified enforcement at `rate_limit_per_min=5`.
- **Docker PostgreSQL + pgvector Blocker (Verified):** Not executed locally because the Windows Docker Desktop daemon is not running (`docker info` error: `failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine ... open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.`). All numbers below are SQLite local measurements only.

## Test Hardware & Corpus

| Dimension | Measured Value |
|---|---|
| **OS** | `Windows-11-10.0.26200-SP0` |
| **CPU Cores** | 8 logical cores |
| **RAM** | 15.8 GB |
| **Python** | `3.14.2` |
| **Corpus Size** | 520 documents / 520 chunks |
| **DB Backend** | SQLite (single-process `TestClient`, WAL mode + 5000ms busy timeout) |
| **Providers** | `FakeLLMClient` + `FakeEmbeddingProvider` + `local_lexical` reranker |

## Profiling Root Causes Found (`cProfile` at 520 Docs)

1. **`VectorRepository` Repeated JSON Decoding & Re-Tokenization (`search` `0.606s` / `chat` `0.623s` per single call):**
   - `VectorType.process_result_value` deserialized `520 * 1536` float JSON strings **twice per hybrid request** (`similarity_search` + `sparse_search`), burning **`0.392s` (65% of request CPU)**.
   - Per-chunk `cosine_similarity` created `1040` separate NumPy arrays in a Python loop instead of a vectorized matrix multiply, and `sparse_search` ran `re.findall` across all 520 chunks on every call.
2. **`VisualAnalyticsService` 520-Query N+1 Loop (`visual_heatmap` `0.634s` per single call):**
   - `_cite_from_doc()` executed `522` separate `SELECT ... FROM chunks` queries (`0.484s`) inside loops and decoded full `Chunk.embedding` columns even though visuals only need `(chunk_id, document_id, content)`. Same N+1 pattern existed in `recurrence_radar`, `sync_and_list_actions`, and `executive_brief`.
3. **SQLite Default Journal & Single-Writer Lock Contention:**
   - Default rollback journal caused `sqlite3.OperationalError: database is locked` failures under 50–100 concurrent threads.

## Optimizations Applied
- **`backend/app/repositories/vector_repo.py`:** Added per-workspace cached snapshot (`_WorkspaceIndex`, invalidated via `(COUNT(id), MAX(created_at), MAX(id))` + per-workspace build lock) storing an L2-normalized float32 NumPy matrix for single-shot BLAS dot products (`E @ q_unit` + `np.argpartition`) and a pre-tokenized BM25 inverted postings index.
- **`backend/app/services/visual_analytics_service.py`:** Replaced N+1 `_cite_from_doc` / chunk queries across `service_risk_heatmap`, `recurrence_radar`, `sync_and_list_actions`, and `executive_brief` with a single batched `_batch_chunks_by_doc()` scalar query excluding `Chunk.embedding`.
- **`backend/app/db/session.py`:** Enabled SQLite `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `PRAGMA synchronous=NORMAL`, and `pool_size=20, max_overflow=30` for file SQLite URLs.

## Before vs After at 10 Concurrency (Target: p95 < 1000ms)

| Workload (10 Concurrency) | Before p50 (ms) | After p50 (ms) | Before p95 (ms) | After p95 (ms) | Before RPS | After RPS | Target `< 1s p95` |
|---|---:|---:|---:|---:|---:|---:|---|
| `search` | 4523.47 | **677.80** | 4735.72 | **729.44** | 2.11 | **13.63** | **PASS (`6.5x` faster)** |
| `chat_fake_llm` | 3201.78 | **341.52** | 4635.29 | **811.22** | 2.15 | **12.22** | **PASS (`5.7x` faster)** |
| `visual_heatmap` | 4252.79 | **379.25** | 4286.85 | **419.41** | 2.33 | **23.67** | **PASS (`10.2x` faster)** |
| `agent_1step` | 3417.00 | **277.96** | 4317.81 | **381.21** | 2.32 | **25.85** | **PASS (`11.3x` faster)** |

## Full After-Optimization Matrix (10 / 50 / 100 Concurrency, SQLite)

| Workload | Concurrency | Requests | Errors (Before -> After) | RPS | p50 (ms) | p95 (ms) | p99 (ms) |
|---|---:|---:|---:|---:|---:|---:|---:|
| `search` | 10 | 10 | `0 -> 0` | 13.63 | 677.80 | 729.44 | 729.44 |
| `chat_fake_llm` | 10 | 10 | `0 -> 0` | 12.22 | 341.52 | 811.22 | 811.22 |
| `visual_heatmap` | 10 | 10 | `0 -> 0` | 23.67 | 379.25 | 419.41 | 419.41 |
| `agent_1step` | 10 | 10 | `0 -> 0` | 25.85 | 277.96 | 381.21 | 381.21 |
| `search` | 50 | 50 | `2 -> 0` | 20.12 | 1997.87 | 2403.57 | 2463.20 |
| `chat_fake_llm` | 50 | 50 | `23 -> 0` | 10.78 | 1801.34 | 4391.92 | 4510.63 |
| `visual_heatmap` | 50 | 50 | `0 -> 0` | 20.77 | 2134.12 | 2360.68 | 2387.48 |
| `agent_1step` | 10 (20 total) | 20 | `1 -> 0` | 21.47 | 453.29 | 593.89 | 684.11 |
| `search` | 100 | 100 | `27 -> 0` | 19.87 | 3009.85 | 4591.45 | 4780.79 |
| `chat_fake_llm` | 100 | 100 | `43 -> 5` | 16.57 | 2702.30 | 5599.73 | 5891.70 |
| `visual_heatmap` | 100 | 100 | `25 -> 0` | 19.64 | 3030.64 | 4686.96 | 4704.51 |
| `agent_1step` | 10 (20 total) | 20 | `0 -> 0` | 22.77 | 396.09 | 511.75 | 664.97 |

## Rate-Limit Burst Verification
- **Public API Key (`rate_limit_per_min=5`, 12 requests):** `HTTP 200: 5`, `HTTP 429: 7`.
