# Enterprise Intelligence Platform — Target Architecture

No secrets, cloud IPs, instance IDs, or tunnel URLs appear in this document.

## Logical Architecture

```mermaid
flowchart LR
    subgraph SOURCES ["1. Knowledge Sources"]
        S1["Postmortems & Runbooks (MD / PDF / DOCX)"]
        S2["Tables & Metrics (CSV / XLSX)"]
        S3["Presentations & Exports (PPTX / HTML)"]
        S4["Phase 2: GitHub / Slack / Jira / Confluence / Drive"]
    end

    subgraph INGEST ["2. Ingestion Pipeline"]
        I1["Multi-Format Parser + Table Extractor"]
        I2["Optional OCR Hook (feature-flagged OFF)"]
        I3["SHA-256 Dedupe & Version Metadata"]
        I4["Recursive Semantic Chunker"]
    end

    subgraph STORE ["3. Knowledge Store"]
        D1[("PostgreSQL 16 + pgvector\n(SQLite fallback for dev/tests)")]
        D2["Metadata Indexes\nsource · date · service · severity · owner · doc_type · version"]
        D3["Feedback & Eval Queue"]
    end

    subgraph RETRIEVAL ["4. Retrieval Core"]
        R1["Query Rewriter & Multi-Hop Decomposer"]
        R2["Pre-Retrieval Metadata + ACL Filters"]
        R3["Hybrid Search (Dense + BM25)"]
        R4["Reciprocal Rank Fusion (k=60)"]
        R5["Reranker Stage (default: local lexical · optional config: cross_encoder)"]
        R6["Freshness & Version-Aware Ranking"]
    end

    subgraph AGENT ["5. Grounding & Agent Layer"]
        A1["Evidence Sufficiency Gate + Contradiction Check"]
        A2["LLM Router (OpenAI / Anthropic / FakeLLM offline)"]
        A3["Claim Grounding & Confidence Scorer"]
        A4["Investigation Agent (Search / Analyze / Report)"]
    end

    subgraph SURFACES ["6. Product Surfaces"]
        U1["Grounded Chat + Citation Drawer"]
        U2["Incident Timeline"]
        U3["Causal Chain Graph"]
        U4["Evidence Confidence Board"]
        U5["Filtered Search & Knowledge Base"]
        U6["Evaluation & Feedback Queue"]
    end

    SOURCES --> INGEST --> STORE --> RETRIEVAL --> AGENT --> SURFACES

    subgraph CROSS ["Cross-Cutting Guarantees"]
        C1["Evaluation (150-q Golden Set + CI Gate)"]
        C2["Observability (llm_logs + optional Langfuse)"]
        C3["Guardrails (Prompt-Injection XML Isolation + Abstention)"]
    end

    CROSS -.-> RETRIEVAL
    CROSS -.-> AGENT
    CROSS -.-> SURFACES
```

## Core Design Principles

1. **Workspace & Filter Isolation Before Scoring:** All metadata filters (`source`, `date range`, `service`, `severity`, `owner`, `doc_type`) execute strictly before retrieval ranking — and Phase 2 ACL checks plug into the exact same pre-retrieval boundary.
2. **Version-Aware Truth:** Every document carries `version`, `effective_date`, and `is_superseded`. Newer versions rank ahead of stale versions; superseded citations carry an explicit badge; contradiction detection compares dates across competing numeric/state claims.
3. **Provider Abstraction Everywhere:** Embeddings, LLMs, rerankers (local lexical deterministic default; optional `RERANKER_PROVIDER=cross_encoder` with `sentence-transformers`), OCR, and eval judges all sit behind clean interfaces with offline deterministic defaults so zero spend is required for CI or demos.
4. **No Visual Without Evidence:** Every timeline event, causal edge, and confidence claim resolves back to a stored `chunk_id` and `document_id`.
