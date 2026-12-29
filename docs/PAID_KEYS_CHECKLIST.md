# Paid Keys Flip-to-Live Checklist (EIP)

Everything in Phases 0–1 runs with **zero paid API calls**. When you decide to switch on live providers, set these environment variables and redeploy — no code changes required.

| Capability | Offline Default | Env Vars to Flip Live | Notes |
| :--- | :--- | :--- | :--- |
| **Primary / Fallback LLM** | `USE_FAKE_LLM=true` | `USE_FAKE_LLM=false`, `PRIMARY_LLM_PROVIDER=openai\|anthropic`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Circuit-breaker failover already wired in `llm/router.py` |
| **Embeddings** | `USE_FAKE_EMBEDDINGS=true` | `USE_FAKE_EMBEDDINGS=false`, `OPENAI_API_KEY`, `EMBEDDING_MODEL=text-embedding-3-small` | Re-index corpus after switching from fake to real embeddings |
| **Reranker Stage** | `RERANKER_PROVIDER=local_lexical` (deterministic local lexical scorer) | `RERANKER_PROVIDER=cross_encoder` (+ install `sentence-transformers`), optional `RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2` | Config-selectable option; cross-encoder runs locally/free on CPU when `sentence-transformers` is installed |
| **LLM Evaluation Judge** | `EVAL_USE_LLM_JUDGE=false` | `EVAL_USE_LLM_JUDGE=true` (+ live LLM key) | Optional; offline deterministic judge remains default in CI |
| **OCR for Scanned PDFs** | `ENABLE_OCR=false` | `ENABLE_OCR=true` (+ Tesseract or cloud OCR provider) | Feature-flagged OFF by default |
| **Observability (Langfuse)** | Disabled gracefully | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | Local `llm_logs` DB table always active |
| **Demo Login Password** | Server-side ephemeral/env | `DEMO_MODE_ENABLED=true`, optional `DEMO_ACCOUNT_PASSWORD` (server-side only!) | Never expose via `VITE_*` frontend variables |
