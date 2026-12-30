"""One-command local demo bootstrapper (zero spend, offline providers).

Initializes DB schema, ensures demo user/workspace, seeds 520 realistic synthetic docs
idempotently, and launches Uvicorn + instructions for Frontend Vite UI.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def bootstrap_demo_env() -> dict:
    os.environ.setdefault("ENVIRONMENT", "development")
    os.environ.setdefault("USE_FAKE_LLM", "true")
    os.environ.setdefault("USE_FAKE_EMBEDDINGS", "true")
    os.environ.setdefault("DEMO_MODE_ENABLED", "true")

    from backend.app.db.session import init_db
    from scripts.seed_realistic_corpus import seed

    init_db()
    summary = seed(count=520)
    return summary


if __name__ == "__main__":
    info = bootstrap_demo_env()
    print(f"Demo corpus ready (offline zero-spend mode): {info}")
    print("Starting FastAPI backend at http://127.0.0.1:8000 ...")
    print("Run `cd frontend && npm run dev -- --host 127.0.0.1 --port 3000` in a second terminal and open http://127.0.0.1:3000")
    subprocess.run(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=str(REPO_ROOT),
        check=True,
    )
