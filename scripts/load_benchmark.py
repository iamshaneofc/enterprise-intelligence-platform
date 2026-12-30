"""Phase 5 Local Load & Latency Benchmark (Zero Spend, Offline Providers).

Measures p50/p95/p99 latency and throughput on a 520-doc seeded corpus
for search, chat (FakeLLM), visuals, agent, and Public API rate limiting
across concurrency levels (10, 50, 100 simulated concurrent users).
"""
from __future__ import annotations

import json
import math
import os
import platform
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _pct(vals: List[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, max(0, math.ceil((p / 100.0) * len(s)) - 1))
    return round(s[idx], 2)


def main() -> None:
    tmp_dir = Path(tempfile.mkdtemp(prefix="eip_bench_"))
    db_path = tmp_dir / "bench_520.db"
    os.environ["ENVIRONMENT"] = "test"
    os.environ["USE_FAKE_LLM"] = "true"
    os.environ["USE_FAKE_EMBEDDINGS"] = "true"
    os.environ["SECRET_KEY"] = "benchmark-local-test-key"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"

    from fastapi.testclient import TestClient
    from backend.app.db.session import SessionLocal, init_db
    from backend.app.main import app
    from backend.app.models.document import Chunk, Document
    from scripts.seed_realistic_corpus import seed

    init_db()
    seed(count=520)
    client = TestClient(app)
    token = client.post("/api/v1/auth/demo-login").json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    ws_id = client.get("/api/v1/workspaces", headers=headers).json()[0]["id"]

    db = SessionLocal()
    try:
        doc_count = db.query(Document).filter(Document.workspace_id == ws_id).count()
        chunk_count = db.query(Chunk).filter(Chunk.workspace_id == ws_id).count()
    finally:
        db.close()

    # Disable auth general middleware throttling inside pure latency bench, keep Public API key limit test separate
    from backend.app.core.config import settings
    settings.RATE_LIMIT_GENERAL = 100000

    local_tls = threading.local()

    def get_client() -> TestClient:
        if not hasattr(local_tls, "c"):
            local_tls.c = TestClient(app)
        return local_tls.c

    def run_workload(name: str, fn, total_requests: int, concurrency: int) -> Dict[str, object]:
        latencies: List[float] = []
        errors = 0
        t0 = time.perf_counter()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futs = [pool.submit(fn) for _ in range(total_requests)]
            for f in as_completed(futs):
                try:
                    ms, ok = f.result()
                    latencies.append(ms)
                    if not ok:
                        errors += 1
                except Exception:
                    errors += 1
        elapsed = max(0.001, time.perf_counter() - t0)
        return {
            "workload": name,
            "concurrency": concurrency,
            "requests": total_requests,
            "errors": errors,
            "rps": round(total_requests / elapsed, 2),
            "p50_ms": _pct(latencies, 50),
            "p95_ms": _pct(latencies, 95),
            "p99_ms": _pct(latencies, 99),
        }

    def op_search():
        c = get_client()
        s = time.perf_counter()
        r = c.post(f"/api/v1/workspaces/{ws_id}/search/filtered", json={"query": "payments-api connection pool timeout", "top_k": 5}, headers=headers)
        return (time.perf_counter() - s) * 1000.0, r.status_code == 200

    def op_chat():
        c = get_client()
        s = time.perf_counter()
        r = c.post(f"/api/v1/workspaces/{ws_id}/chat", json={"query": "What caused payments-api pool saturation?", "workspace_id": ws_id, "top_k": 5}, headers=headers)
        return (time.perf_counter() - s) * 1000.0, r.status_code == 200

    def op_visual():
        c = get_client()
        s = time.perf_counter()
        r = c.get(f"/api/v1/workspaces/{ws_id}/visuals/risk-heatmap", headers=headers)
        return (time.perf_counter() - s) * 1000.0, r.status_code == 200

    def op_agent():
        c = get_client()
        s = time.perf_counter()
        r = c.post(f"/api/v1/workspaces/{ws_id}/agent/investigate", json={"task": "Investigate pool saturation", "workspace_id": ws_id, "max_steps": 1}, headers=headers)
        return (time.perf_counter() - s) * 1000.0, r.status_code == 201

    results = []
    for conc in (10, 50, 100):
        results.append(run_workload("search", op_search, total_requests=conc, concurrency=conc))
        results.append(run_workload("chat_fake_llm", op_chat, total_requests=conc, concurrency=conc))
        results.append(run_workload("visual_heatmap", op_visual, total_requests=conc, concurrency=conc))
        results.append(run_workload("agent_1step", op_agent, total_requests=min(conc, 20), concurrency=min(conc, 10)))

    # Public API Key Rate Limit Burst Test (limit = 5 / min, send 12 concurrent calls -> expect 429s)
    kres = client.post(
        f"/api/v1/workspaces/{ws_id}/admin/api-keys",
        json={"name": "bench-rate-limit", "rate_limit_per_min": 5},
        headers=headers,
    ).json()
    raw_key = kres["api_key"]
    status_counts: Dict[int, int] = {}
    for _ in range(12):
        pr = client.post("/api/v1/public/search", json={"query": "pool timeout"}, headers={"X-API-Key": raw_key})
        status_counts[pr.status_code] = status_counts.get(pr.status_code, 0) + 1

    # Gather real RAM via ctypes on Windows or /proc/meminfo on Linux
    ram_gb = None
    try:
        import ctypes

        class MEMSTAT(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]

        m = MEMSTAT()
        m.dwLength = ctypes.sizeof(m)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        ram_gb = round(m.ullTotalPhys / (1024 ** 3), 1)
    except Exception:
        pass

    output = {
        "hardware": {
            "os": platform.platform(),
            "cpu_cores": os.cpu_count(),
            "ram_gb": ram_gb,
            "python": platform.python_version(),
        },
        "corpus": {
            "documents": doc_count,
            "chunks": chunk_count,
            "database": "SQLite (in-process TestClient; Docker Postgres+pgvector daemon stopped)",
            "providers": "FakeLLMClient + FakeEmbeddingProvider + local_lexical reranker",
        },
        "benchmarks": results,
        "rate_limit_burst_12reqs_limit5": status_counts,
    }
    print(json.dumps(output, indent=2))
    shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
