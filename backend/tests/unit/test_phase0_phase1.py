"""Phase 0 + Phase 1 verification tests (zero paid API calls)."""
from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.db.session import init_db
from backend.app.document_processing.parsers import DocumentParser
from backend.app.main import app
from backend.app.retrieval.filters import RetrievalFilters, matches_filters
from backend.app.retrieval.query_rewriter import rewrite_and_decompose
from backend.app.retrieval.reranker import (
    LocalLexicalReranker,
    NoOpReranker,
    RerankCandidate,
    compute_freshness_adjustment,
)
from scripts.seed_realistic_corpus import build_corpus_docs


# ── Phase 0: Server-side demo login (no password leaked to frontend) ─────────


def test_demo_login_works_and_respects_flag():
    init_db()
    client = TestClient(app)
    orig = settings.DEMO_MODE_ENABLED
    try:
        settings.DEMO_MODE_ENABLED = True
        res = client.post("/api/v1/auth/demo-login")
        assert res.status_code == 200
        data = res.json()
        assert "access_token" in data
        assert "password" not in json.dumps(data).lower()

        settings.DEMO_MODE_ENABLED = False
        res_off = client.post("/api/v1/auth/demo-login")
        assert res_off.status_code == 403
    finally:
        settings.DEMO_MODE_ENABLED = orig


# ── Phase 1: Query rewriting, metadata filters, reranker, freshness ──────────


def test_query_rewriter_decomposes_multi_hop_and_expands_acronyms():
    plan = rewrite_and_decompose("What caused the db pool outage and how did p95 latency recover?")
    assert plan.is_multi_hop is True
    assert len(plan.sub_queries) >= 2
    assert any("database" in t or "postgresql" in t for t in plan.expanded_terms)


def test_metadata_filters_enforce_pre_retrieval_matching():
    meta_active = {
        "source": "confluence",
        "service": "payments-api",
        "severity": "SEV-1",
        "owner": "sre-payments",
        "doc_type": "postmortem",
        "effective_date": "2026-04-10",
        "is_superseded": False,
    }
    meta_stale = {**meta_active, "effective_date": "2025-01-01", "is_superseded": True}

    f = RetrievalFilters(service="payments-api", severity="SEV-1", date_from="2026-01-01", include_superseded=False)
    assert matches_filters(meta_active, f) is True
    assert matches_filters(meta_stale, f) is False


def test_reranker_and_freshness_prefer_canonical_v2_over_superseded_v1():
    v1_adj, v1_sup = compute_freshness_adjustment({"version": "1.0", "effective_date": "2024-06-01", "is_superseded": True})
    v2_adj, v2_sup = compute_freshness_adjustment({"version": "2.0", "effective_date": "2026-11-01", "is_superseded": False})
    assert v1_sup is True and v2_sup is False
    assert v2_adj > v1_adj

    candidates = [
        RerankCandidate(
            chunk_id="stale",
            content="Database connection pool timeout was 50 connections.",
            document_title="DB Runbook v1",
            section_header="Limits",
            rrf_score=0.032,
            doc_metadata={"version": "1.0", "effective_date": "2024-06-01", "is_superseded": True},
        ),
        RerankCandidate(
            chunk_id="fresh",
            content="Database connection pool limit raised to 200 connections for peak traffic.",
            document_title="DB Runbook v2",
            section_header="Database Pool Limits",
            rrf_score=0.030,
            doc_metadata={"version": "2.0", "effective_date": "2026-11-01", "is_superseded": False},
        ),
    ]
    ranked = LocalLexicalReranker().rerank("database connection pool limit 200", candidates, enable_freshness=True)
    assert ranked[0].chunk_id == "fresh"
    assert ranked[1].is_superseded is True

    noop = NoOpReranker().rerank("database", candidates, enable_freshness=False)
    assert noop[0].chunk_id == "stale"


# ── Phase 1: Multi-format table-aware parsers (DOCX, XLSX, PPTX, HTML) ───────


def test_html_parser_preserves_heading_and_table(tmp_path: Path):
    html_file = tmp_path / "incident.html"
    html_file.write_text(
        """
        <html><head><style>body{color:red}</style></head><body>
          <h1>INC-501 Summary</h1>
          <p>Peak error rate reached 4.2%.</p>
          <table>
            <tr><th>Metric</th><th>Peak</th></tr>
            <tr><td>p95 Latency</td><td>610ms</td></tr>
          </table>
        </body></html>
        """,
        encoding="utf-8",
    )
    blocks = DocumentParser.parse(str(html_file), "html")
    joined = "\n".join(b.text for b in blocks)
    assert "INC-501 Summary" in joined
    assert "color:red" not in joined
    assert "| Metric | Peak |" in joined
    assert "| p95 Latency | 610ms |" in joined


def test_docx_parser_preserves_heading_and_table(tmp_path: Path):
    docx_file = tmp_path / "runbook.docx"
    doc_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
      <w:body>
        <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Pool Recovery</w:t></w:r></w:p>
        <w:p><w:r><w:t>Scale replicas by 2.</w:t></w:r></w:p>
        <w:tbl>
          <w:tr><w:tc><w:p><w:r><w:t>Param</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>Value</w:t></w:r></w:p></w:tc></w:tr>
          <w:tr><w:tc><w:p><w:r><w:t>MaxPool</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>200</w:t></w:r></w:p></w:tc></w:tr>
        </w:tbl>
      </w:body>
    </w:document>"""
    with zipfile.ZipFile(docx_file, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)
    blocks = DocumentParser.parse(str(docx_file), "docx")
    joined = "\n".join(b.text for b in blocks)
    assert "Pool Recovery" in joined
    assert "| Param | Value |" in joined
    assert "| MaxPool | 200 |" in joined


def test_xlsx_parser_preserves_sheet_and_table(tmp_path: Path):
    xlsx_file = tmp_path / "slo.xlsx"
    wb_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
      <sheets><sheet name="SLOs" sheetId="1"/></sheets>
    </workbook>"""
    ss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
      <si><t>Service</t></si><si><t>SLO</t></si><si><t>payments-api</t></si><si><t>99.9%</t></si>
    </sst>"""
    sh_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
      <sheetData>
        <row r="1"><c t="s"><v>0</v></c><c t="s"><v>1</v></c></row>
        <row r="2"><c t="s"><v>2</v></c><c t="s"><v>3</v></c></row>
      </sheetData>
    </worksheet>"""
    with zipfile.ZipFile(xlsx_file, "w") as zf:
        zf.writestr("xl/workbook.xml", wb_xml)
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sh_xml)
    blocks = DocumentParser.parse(str(xlsx_file), "xlsx")
    assert blocks[0].section_header == "SLOs"
    assert "| Service | SLO |" in blocks[0].text
    assert "| payments-api | 99.9% |" in blocks[0].text


def test_pptx_parser_preserves_slide_and_table(tmp_path: Path):
    pptx_file = tmp_path / "review.pptx"
    slide_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
      <p:cSld><p:spTree>
        <p:sp><p:txBody><a:p><a:r><a:t>Q4 Incident Review</a:t></a:r></a:p></p:txBody></p:sp>
        <a:tbl>
          <a:tr><a:tc><a:txBody><a:p><a:r><a:t>SEV</a:t></a:r></a:p></a:txBody></a:tc><a:tc><a:txBody><a:p><a:r><a:t>Count</a:t></a:r></a:p></a:txBody></a:tc></a:tr>
          <a:tr><a:tc><a:txBody><a:p><a:r><a:t>SEV-1</a:t></a:r></a:p></a:txBody></a:tc><a:tc><a:txBody><a:p><a:r><a:t>3</a:t></a:r></a:p></a:txBody></a:tc></a:tr>
        </a:tbl>
      </p:spTree></p:cSld>
    </p:sld>"""
    with zipfile.ZipFile(pptx_file, "w") as zf:
        zf.writestr("ppt/slides/slide1.xml", slide_xml)
    blocks = DocumentParser.parse(str(pptx_file), "pptx")
    assert blocks[0].section_header == "Slide 1"
    assert "Q4 Incident Review" in blocks[0].text
    assert "| SEV | Count |" in blocks[0].text


# ── Phase 1: 500+ corpus & 150-question golden dataset integrity ─────────────


def test_seeded_corpus_builder_has_500_plus_docs_contradictions_and_demo_flag():
    docs = build_corpus_docs(520)
    assert len(docs) == 520
    assert all(d["metadata"]["is_demo_data"] is True for d in docs)
    assert any(d["metadata"]["is_superseded"] is True for d in docs)
    assert any(d["metadata"]["has_table"] is True for d in docs)
    assert any(d["metadata"]["needs_ocr"] is True for d in docs)


def test_golden_eval_dataset_has_150_questions_and_hard_negatives():
    path = Path("backend/tests/fixtures/golden_evaluation_dataset.jsonl")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(rows) == 150
    cats = {r["category"] for r in rows}
    assert {"single_document_factoid", "multi_document_synthesis", "incident_timeline", "conflict_handling", "unanswerable", "hard_negative"}.issubset(cats)


# ── Phase 1: Visual Intelligence Slice 1 & Feedback API E2E ──────────────────


def test_visual_intelligence_and_feedback_flow():
    init_db()
    client = TestClient(app)
    login = client.post("/api/v1/auth/demo-login")
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    ws_list = client.get("/api/v1/workspaces", headers=headers).json()
    ws_id = ws_list[0]["id"]

    # Filtered search trace
    sr = client.post(
        f"/api/v1/workspaces/{ws_id}/search/filtered",
        json={"query": "db pool outage and how did latency recover", "service": "payments-api", "enable_reranker": True},
        headers=headers,
    )
    assert sr.status_code == 200
    assert "sub_queries" in sr.json()["trace"]["query_plan"]

    # Visual endpoints return valid structured schemas
    assert client.get(f"/api/v1/workspaces/{ws_id}/visuals/timeline", headers=headers).status_code == 200
    assert client.get(f"/api/v1/workspaces/{ws_id}/visuals/causal-graph?query=database", headers=headers).status_code == 200

    cb = client.post(
        f"/api/v1/workspaces/{ws_id}/visuals/confidence-board",
        json={"question": "What caused the outage?", "answer": "Connection pool exhausted 200 connections. Cloud bill hit $99,999."},
        headers=headers,
    )
    assert cb.status_code == 200
    assert "summary" in cb.json()

    # Feedback submit -> list -> JSONL export
    fb = client.post(
        f"/api/v1/workspaces/{ws_id}/feedback",
        json={
            "question": "Why did payments-api fail?",
            "answer_preview": "Pool exhausted at 50 connections.",
            "rating": "not_helpful",
            "reason": "Cited superseded v1 doc",
            "source_surface": "chat",
        },
        headers=headers,
    )
    assert fb.status_code == 201
    listed = client.get(f"/api/v1/workspaces/{ws_id}/feedback", headers=headers).json()
    assert listed["counts"]["not_helpful"] >= 1
    exported = client.get(f"/api/v1/workspaces/{ws_id}/feedback/export", headers=headers)
    assert exported.status_code == 200
    assert "feedback_not_helpful" in exported.text


def test_upload_html_and_search_trace_and_superseded_citations():
    init_db()
    client = TestClient(app)
    token = client.post("/api/v1/auth/demo-login").json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    ws_id = client.get("/api/v1/workspaces", headers=headers).json()[0]["id"]

    # Upload HTML document via endpoint (verifies expanded MIME type allowlist)
    html_bytes = b"<html><body><h1>Service Runbook v2</h1><p>PostgreSQL pool limit is 400 connections.</p></body></html>"
    up = client.post(
        f"/api/v1/workspaces/{ws_id}/documents/upload",
        headers=headers,
        files={"file": ("service_runbook.html", html_bytes, "text/html")},
    )
    assert up.status_code == 201, up.text
    assert up.json()["document"]["file_type"] == "html"

    # Search endpoint logs query rewrite plan + rerank scores in trace
    sr = client.post(
        f"/api/v1/workspaces/{ws_id}/search",
        headers=headers,
        json={"query": "db pool limit and how did 400 connections work", "workspace_id": ws_id, "top_k": 3},
    )
    assert sr.status_code == 200
    body = sr.json()
    assert body["trace"] is not None
    assert "rerank_scores" in body["trace"]
    assert len(body["trace"]["query_plan"]["sub_queries"]) >= 1

    # Superseded citation labeling & version-date conflict resolution
    from backend.app.models.chunk import Chunk
    from backend.app.retrieval.hybrid import RetrievedChunk
    from backend.app.rag.citations import CitationMap
    from backend.app.rag.evidence_gate import EvidenceSufficiencyGate, EvidenceDecision

    rc_v1 = RetrievedChunk(
        chunk=Chunk(id="c_v1", document_id="d1", workspace_id=ws_id, chunk_index=0, content="Database max_connections pool limit is 100 connections."),
        score=0.72,
        document_title="DB Spec v1",
        is_superseded=True,
        version="1.0",
        rerank_score=0.55,
        doc_metadata={"version": "1.0", "effective_date": "2024-01-01", "is_superseded": True},
    )
    rc_v2 = RetrievedChunk(
        chunk=Chunk(id="c_v2", document_id="d2", workspace_id=ws_id, chunk_index=0, content="Database max_connections pool limit is 400 connections."),
        score=0.88,
        document_title="DB Spec v2",
        is_superseded=False,
        version="2.0",
        rerank_score=0.85,
        doc_metadata={"version": "2.0", "effective_date": "2026-10-01", "is_superseded": False},
    )
    cmap = CitationMap([rc_v1, rc_v2])
    resolved = cmap.resolve("Limit is 100 [c_0] superseded by 400 [c_1].")
    assert resolved[0].is_superseded is True
    assert "[Superseded]" in resolved[0].document_title
    assert resolved[1].is_superseded is False
    assert resolved[1].version == "2.0"

    gate = EvidenceSufficiencyGate()
    assessment = gate.assess_evidence("What is the database max_connections pool limit?", [rc_v2, rc_v1])
    assert assessment.decision == EvidenceDecision.SUFFICIENT
