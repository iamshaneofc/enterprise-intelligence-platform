"""Phase 1 Visual Intelligence, Filtered Search Trace & Answer Feedback API routes."""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user, verify_workspace_access
from backend.app.db.session import get_db
from backend.app.models.chunk import Chunk
from backend.app.models.document import Document
from backend.app.models.feedback import AnswerFeedback
from backend.app.models.user import User
from backend.app.retrieval.filters import RetrievalFilters
from backend.app.retrieval.hybrid import hybrid_retriever
from backend.app.security.acl import build_acl_context, filter_accessible_documents
from backend.app.services.audit_service import record_audit_event
from backend.app.services.governance_service import governance_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["Intelligence & Visuals"])


# ── Schemas ──────────────────────────────────────────────────────────────────


class FilteredSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    top_k: int = Field(default=8, ge=1, le=50)
    mode: str = Field(default="hybrid")
    source: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    service: Optional[str] = None
    severity: Optional[str] = None
    owner: Optional[str] = None
    doc_type: Optional[str] = None
    include_superseded: bool = True
    enable_reranker: bool = True
    enable_query_rewrite: bool = True


class ConfidenceBoardRequest(BaseModel):
    question: str = Field(..., min_length=1)
    answer: str = Field(..., min_length=1)
    top_k: int = Field(default=6, ge=1, le=20)


class FeedbackCreateRequest(BaseModel):
    question: str = Field(..., min_length=1)
    answer_preview: str = Field(..., min_length=1)
    rating: str = Field(..., pattern="^(helpful|not_helpful)$")
    reason: Optional[str] = Field(default=None, max_length=1000)
    conversation_id: Optional[str] = None
    message_id: Optional[str] = None
    agent_run_id: Optional[str] = None
    citations: List[Dict[str, Any]] = Field(default_factory=list)
    source_surface: str = Field(default="chat")


# ── Filtered Hybrid Search + Rerank & Query-Rewrite Trace ────────────────────


@router.post("/search/filtered")
def filtered_search(
    workspace_id: str,
    req: FilteredSearchRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verify_workspace_access(workspace_id, current_user, db)
    filters = RetrievalFilters(
        source=req.source,
        date_from=req.date_from,
        date_to=req.date_to,
        service=req.service,
        severity=req.severity,
        owner=req.owner,
        doc_type=req.doc_type,
        include_superseded=req.include_superseded,
    )
    results, trace = hybrid_retriever.retrieve_with_trace(
        query=req.query,
        workspace_id=workspace_id,
        top_k=req.top_k,
        mode=req.mode,
        db=db,
        filters=filters,
        enable_reranker=req.enable_reranker,
        enable_query_rewrite=req.enable_query_rewrite,
        user_acl=build_acl_context(current_user),
    )
    record_audit_event(
        db,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action="search_filtered",
        query_text=req.query,
        accessed_document_ids=[r.chunk.document_id for r in results],
        metadata={"mode": req.mode, "hits": len(results)},
    )
    return {
        "query": req.query,
        "trace": trace,
        "results": [
            {
                "chunk_id": r.chunk.id,
                "document_id": r.chunk.document_id,
                "document_title": r.document_title,
                "content": r.chunk.content,
                "score": r.score,
                "rrf_score": r.rrf_score,
                "rerank_score": r.rerank_score,
                "freshness_boost": r.freshness_boost,
                "is_superseded": r.is_superseded,
                "version": r.version,
                "metadata": r.doc_metadata,
                "reranker_provider": r.reranker_provider,
            }
            for r in results
        ],
    }


# ── Visual Slice 1: Incident Timeline ────────────────────────────────────────

_TIMELINE_LINE_RE = re.compile(
    r"(\d{1,2}:\d{2})\s*(?:UTC|IST)?\s*[—\-:]\s*(Trigger|Detection|Escalation|Mitigation|Resolution)\s*:?\s*(.+)",
    re.IGNORECASE,
)


def _minutes_from_hhmm(hhmm: str) -> Optional[int]:
    try:
        h, m = hhmm.split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return None


@router.get("/visuals/timeline")
def get_incident_timeline(
    workspace_id: str,
    document_id: Optional[str] = Query(default=None),
    query: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verify_workspace_access(workspace_id, current_user, db)
    """Reconstruct chronological incident timeline with gap & missing-owner flags."""
    q = db.query(Document).filter(Document.workspace_id == workspace_id, Document.is_deleted == False)  # noqa: E712
    if document_id:
        q = q.filter(Document.id == document_id)
    docs = filter_accessible_documents(q.all(), build_acl_context(current_user))
    if query:
        ql = query.lower()
        docs = [d for d in docs if ql in (d.title or "").lower() or ql in json.dumps(d.doc_metadata or {}).lower()]

    events: List[Dict[str, Any]] = []
    target_doc: Optional[Document] = None
    for doc in docs:
        chunks = db.query(Chunk).filter(Chunk.document_id == doc.id, Chunk.workspace_id == workspace_id).all()
        doc_events: List[Dict[str, Any]] = []
        owner = str((doc.doc_metadata or {}).get("owner") or "").strip()
        for ch in chunks:
            for line in (ch.content or "").splitlines():
                m = _TIMELINE_LINE_RE.search(line)
                if not m:
                    continue
                ts_str, stage, desc = m.group(1), m.group(2).lower(), m.group(3).strip()
                missing_owner = ("unassigned" in desc.lower()) or (stage in ("escalation", "mitigation") and not owner)
                doc_events.append(
                    {
                        "id": f"{ch.id}:{ts_str}:{stage}",
                        "timestamp": f"{ts_str} UTC",
                        "minutes": _minutes_from_hhmm(ts_str),
                        "stage": stage,
                        "description": desc,
                        "owner": None if missing_owner else (owner or "oncall"),
                        "owner_missing": missing_owner,
                        "document_id": doc.id,
                        "document_title": doc.title,
                        "chunk_id": ch.id,
                        "excerpt": ch.content[:400],
                        "is_superseded": bool((doc.doc_metadata or {}).get("is_superseded", False)),
                    }
                )
        if doc_events:
            target_doc = doc
            events = doc_events
            break

    events.sort(key=lambda e: e["minutes"] if e["minutes"] is not None else 9999)
    gaps: List[Dict[str, Any]] = []
    for prev, cur in zip(events, events[1:]):
        if prev["minutes"] is not None and cur["minutes"] is not None:
            delta = cur["minutes"] - prev["minutes"]
            if delta > 30:
                gaps.append(
                    {
                        "after_event_id": prev["id"],
                        "before_event_id": cur["id"],
                        "from_time": prev["timestamp"],
                        "to_time": cur["timestamp"],
                        "gap_minutes": delta,
                        "warning": f"{delta}m unaccounted gap between {prev['stage']} and {cur['stage']}",
                    }
                )

    return {
        "document_id": target_doc.id if target_doc else None,
        "document_title": target_doc.title if target_doc else None,
        "events": events,
        "gaps": gaps,
        "missing_owner_count": sum(1 for e in events if e["owner_missing"]),
        "is_demo_data": bool((target_doc.doc_metadata or {}).get("is_demo_data", False)) if target_doc else False,
    }


# ── Visual Slice 1: Causal Chain Graph ───────────────────────────────────────


@router.get("/visuals/causal-graph")
def get_causal_graph(
    workspace_id: str,
    query: str = Query(default="root cause database pool latency"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verify_workspace_access(workspace_id, current_user, db)
    """Build evidence-backed cause -> effect -> blast_radius graph (cited solid vs inferred dashed)."""
    hits = hybrid_retriever.retrieve(
        query=query,
        workspace_id=workspace_id,
        top_k=5,
        db=db,
        user_acl=build_acl_context(current_user),
    )
    nodes: List[Dict[str, Any]] = []
    edges: List[Dict[str, Any]] = []

    if not hits:
        return {"query": query, "nodes": [], "edges": [], "note": "Insufficient evidence to build causal chain."}

    seen_services: set[str] = set()
    for idx, hit in enumerate(hits):
        text = hit.chunk.content or ""
        svc = str(hit.doc_metadata.get("service") or f"component-{idx+1}")
        cause_id = f"cause-{idx}"
        effect_id = f"effect-{idx}"
        blast_id = f"blast-{svc}"

        citation = {
            "document_id": hit.chunk.document_id,
            "document_title": hit.document_title,
            "chunk_id": hit.chunk.id,
            "excerpt": text[:360],
            "is_superseded": hit.is_superseded,
            "version": hit.version,
        }

        cause_label = "Config / Retry Storm" if "retry" in text.lower() else ("Pool Exhaustion" if "pool" in text.lower() else f"Trigger in {svc}")
        effect_label = f"Elevated 5xx / Latency ({svc})" if ("5xx" in text.lower() or "latency" in text.lower()) else f"Degraded {svc}"
        nodes.append({"id": cause_id, "type": "cause", "label": cause_label, "evidence_strength": "strong" if hit.score > 0.35 else "partial", "citation": citation})
        nodes.append({"id": effect_id, "type": "effect", "label": effect_label, "evidence_strength": "strong" if hit.score > 0.35 else "partial", "citation": citation})
        edges.append({"id": f"e-{cause_id}-{effect_id}", "source": cause_id, "target": effect_id, "edge_type": "cited", "label": "documented cause", "citation": citation})

        if svc not in seen_services:
            seen_services.add(svc)
            blast_cited = ("blast radius" in text.lower() or "downstream" in text.lower() or "checkout" in text.lower())
            nodes.append({"id": blast_id, "type": "blast_radius", "label": f"Downstream Impact: {svc}", "evidence_strength": "strong" if blast_cited else "inferred", "citation": citation})
            edges.append(
                {
                    "id": f"e-{effect_id}-{blast_id}",
                    "source": effect_id,
                    "target": blast_id,
                    "edge_type": "cited" if blast_cited else "inferred",
                    "label": "cited impact" if blast_cited else "inferred propagation",
                    "citation": citation,
                }
            )
        if idx >= 2:
            break

    return {"query": query, "nodes": nodes, "edges": edges}


# ── Visual Slice 1: Evidence Confidence Board ────────────────────────────────


@router.post("/visuals/confidence-board")
def build_confidence_board(
    workspace_id: str,
    req: ConfidenceBoardRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verify_workspace_access(workspace_id, current_user, db)
    """Score per-claim evidence strength (strong / partial / contradicted / no_evidence)."""
    hits = hybrid_retriever.retrieve(
        query=req.question,
        workspace_id=workspace_id,
        top_k=req.top_k,
        db=db,
        user_acl=build_acl_context(current_user),
    )
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", req.answer) if len(s.strip()) >= 12][:12]

    claims: List[Dict[str, Any]] = []
    for idx, sent in enumerate(sentences):
        s_tokens = {t for t in re.findall(r"[a-zA-Z0-9_\-]{3,}", sent.lower())}
        s_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", sent))
        supporting = []
        contradicting = []
        best_overlap = 0.0

        for h in hits:
            h_tokens = {t for t in re.findall(r"[a-zA-Z0-9_\-]{3,}", (h.chunk.content or "").lower())}
            ov = len(s_tokens & h_tokens) / max(len(s_tokens), 1)
            if ov > best_overlap:
                best_overlap = ov
            cite_obj = {
                "document_id": h.chunk.document_id,
                "document_title": h.document_title,
                "chunk_id": h.chunk.id,
                "excerpt": (h.chunk.content or "")[:280],
                "version": h.version,
                "is_superseded": h.is_superseded,
                "overlap": round(ov, 3),
            }
            if ov >= 0.35:
                h_nums = set(re.findall(r"\b\d+(?:\.\d+)?\b", h.chunk.content or ""))
                if s_nums and h_nums and not (s_nums & h_nums) and h.is_superseded:
                    contradicting.append(cite_obj)
                else:
                    supporting.append(cite_obj)

        if contradicting and supporting:
            strength = "contradicted"
        elif best_overlap >= 0.45 and supporting:
            strength = "strong"
        elif best_overlap >= 0.25 and supporting:
            strength = "partial"
        else:
            strength = "no_evidence"

        claims.append(
            {
                "id": f"claim-{idx}",
                "text": sent,
                "strength": strength,
                "confidence": round(min(best_overlap, 1.0), 3),
                "supporting": supporting[:3],
                "contradicting": contradicting[:2],
            }
        )

    return {
        "question": req.question,
        "claims": claims,
        "summary": {
            "strong": sum(1 for c in claims if c["strength"] == "strong"),
            "partial": sum(1 for c in claims if c["strength"] == "partial"),
            "contradicted": sum(1 for c in claims if c["strength"] == "contradicted"),
            "no_evidence": sum(1 for c in claims if c["strength"] == "no_evidence"),
        },
    }


# ── Answer Feedback (routed to Evaluation Queue) ─────────────────────────────


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def submit_feedback(
    workspace_id: str,
    req: FeedbackCreateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verify_workspace_access(workspace_id, current_user, db)
    row = AnswerFeedback(
        workspace_id=workspace_id,
        user_id=current_user.id,
        conversation_id=req.conversation_id,
        message_id=req.message_id,
        agent_run_id=req.agent_run_id,
        question=req.question,
        answer_preview=req.answer_preview[:1000],
        rating=req.rating,
        reason=req.reason,
        citations_json=req.citations,
        source_surface=req.source_surface,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {
        "id": row.id,
        "rating": row.rating,
        "reason": row.reason,
        "created_at": row.created_at.isoformat(),
    }


@router.get("/feedback")
def list_feedback(
    workspace_id: str,
    rating: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verify_workspace_access(workspace_id, current_user, db)
    q = db.query(AnswerFeedback).filter(AnswerFeedback.workspace_id == workspace_id)
    if rating in ("helpful", "not_helpful"):
        q = q.filter(AnswerFeedback.rating == rating)
    rows = q.order_by(AnswerFeedback.created_at.desc()).limit(limit).all()
    return {
        "items": [
            {
                "id": r.id,
                "question": r.question,
                "answer_preview": r.answer_preview,
                "rating": r.rating,
                "reason": r.reason,
                "source_surface": r.source_surface,
                "citations": r.citations_json,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
        "counts": {
            "total": len(rows),
            "helpful": sum(1 for r in rows if r.rating == "helpful"),
            "not_helpful": sum(1 for r in rows if r.rating == "not_helpful"),
        },
    }


@router.get("/feedback/export", response_class=PlainTextResponse)
def export_feedback_jsonl(
    workspace_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    verify_workspace_access(workspace_id, current_user, db)
    """Export collected answer feedback as JSONL formatted for the evaluation queue."""
    rows = (
        db.query(AnswerFeedback)
        .filter(AnswerFeedback.workspace_id == workspace_id)
        .order_by(AnswerFeedback.created_at.desc())
        .all()
    )
    lines = [
        json.dumps(
            {
                "question_id": f"fb_{r.id[:8]}",
                "question": r.question,
                "category": "feedback_not_helpful" if r.rating == "not_helpful" else "feedback_helpful",
                "rating": r.rating,
                "reason": r.reason or "",
                "expected_citations": [c.get("document_title") for c in (r.citations_json or []) if isinstance(c, dict) and c.get("document_title")],
                "answer_preview": r.answer_preview,
            }
        )
        for r in rows
    ]
    return "\n".join(lines)


# ── Phase 3 Analytical Visuals: Coverage, Decay Forecast, Contradictions ─────


def _first_chunk_citation(doc: Document, workspace_id: str, db: Session) -> Optional[Dict[str, Any]]:
    ch = (
        db.query(Chunk)
        .filter(Chunk.document_id == doc.id, Chunk.workspace_id == workspace_id)
        .order_by(Chunk.chunk_index.asc())
        .first()
    )
    if not ch:
        return None
    meta = doc.doc_metadata or {}
    return {
        "document_id": doc.id,
        "document_title": doc.title,
        "chunk_id": ch.id,
        "excerpt": (ch.content or "")[:360],
        "is_superseded": bool(meta.get("is_superseded", False)),
        "version": str(meta.get("version") or doc.source_version) if (meta.get("version") or doc.source_version) else None,
    }


@router.get("/visuals/coverage-map")
def get_knowledge_coverage_map(
    workspace_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Build ACL-filtered service x doc_type coverage matrix highlighting missing runbooks/postmortems."""
    verify_workspace_access(workspace_id, current_user, db)
    docs = filter_accessible_documents(
        db.query(Document).filter(Document.workspace_id == workspace_id, Document.is_deleted == False).all(),  # noqa: E712
        build_acl_context(current_user),
    )

    baseline_types = ["postmortem", "runbook", "adr", "incident_thread", "specification"]
    discovered_types = set(baseline_types)
    services_map: Dict[str, Dict[str, List[Document]]] = {}

    for doc in docs:
        meta = doc.doc_metadata or {}
        service = str(meta.get("service") or "shared-platform").strip()
        doc_type = str(meta.get("doc_type") or doc.file_type or "document").strip().lower()
        discovered_types.add(doc_type)
        services_map.setdefault(service, {}).setdefault(doc_type, []).append(doc)

    doc_types = [t for t in baseline_types if t in discovered_types] + sorted(discovered_types - set(baseline_types))
    rows: List[Dict[str, Any]] = []
    gap_count = 0

    for service in sorted(services_map.keys()):
        cells: Dict[str, Any] = {}
        covered_core = 0
        for dt in doc_types:
            cell_docs = services_map[service].get(dt, [])
            is_gap = dt in ("postmortem", "runbook") and len(cell_docs) == 0
            if is_gap:
                gap_count += 1
            if dt in ("postmortem", "runbook", "adr") and len(cell_docs) > 0:
                covered_core += 1
            sample_cite = _first_chunk_citation(cell_docs[0], workspace_id, db) if cell_docs else None
            cells[dt] = {
                "count": len(cell_docs),
                "is_gap": is_gap,
                "stale_count": sum(1 for d in cell_docs if bool((d.doc_metadata or {}).get("is_superseded", False))),
                "citation": sample_cite,
            }
        rows.append(
            {
                "service": service,
                "total_docs": sum(len(v) for v in services_map[service].values()),
                "coverage_pct": round((covered_core / 3.0) * 100),
                "cells": cells,
            }
        )

    return {
        "workspace_id": workspace_id,
        "doc_types": doc_types,
        "services": rows,
        "summary": {
            "total_accessible_docs": len(docs),
            "service_count": len(rows),
            "coverage_gaps": gap_count,
        },
    }


@router.get("/visuals/decay-forecast")
def get_knowledge_decay_forecast(
    workspace_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Forecast 30/60/90-day knowledge staleness across ACL-visible docs with clickable citations."""
    ws = verify_workspace_access(workspace_id, current_user, db)
    report = governance_service.compute_freshness_report(
        workspace=ws,
        user_acl=build_acl_context(current_user),
        db=db,
    )
    enriched: List[Dict[str, Any]] = []
    buckets = {"stale_now": 0, "decay_30d": 0, "decay_60d": 0, "healthy_90d_plus": 0, "superseded": 0}
    for entry in report["documents"]:
        doc = db.query(Document).filter(Document.id == entry["document_id"]).first()
        cite = _first_chunk_citation(doc, workspace_id, db) if doc else None
        rem = entry["days_until_stale"]
        if entry["status"] == "superseded":
            horizon = "superseded"
        elif rem < 0 or entry["status"] == "stale":
            horizon = "stale_now"
        elif rem <= 30:
            horizon = "decay_30d"
        elif rem <= 60:
            horizon = "decay_60d"
        else:
            horizon = "healthy_90d_plus"
        buckets[horizon] += 1
        enriched.append({**entry, "horizon": horizon, "citation": cite})

    return {
        "workspace_id": workspace_id,
        "freshness_sla_days": report["freshness_sla_days"],
        "buckets": buckets,
        "alerts_count": len(report["alerts"]),
        "items": sorted(enriched, key=lambda x: x["days_until_stale"]),
    }


_METRIC_SPEC_RE = re.compile(
    r"\b(max_connections|pool|timeout|latency|p95|p99|limit|ttl|threshold|retries|replicas)\b[^.\n]{0,45}?\b(\d+(?:\.\d+)?)\s*(ms|s|m|h|days?|%|connections?|mb|gb)?",
    re.IGNORECASE,
)


@router.get("/visuals/contradiction-map")
def get_contradiction_map(
    workspace_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Detect numerical metric disagreements across ACL-visible docs for the same service & metric."""
    verify_workspace_access(workspace_id, current_user, db)
    docs = filter_accessible_documents(
        db.query(Document).filter(Document.workspace_id == workspace_id, Document.is_deleted == False).all(),  # noqa: E712
        build_acl_context(current_user),
    )

    claims_by_key: Dict[tuple[str, str], List[Dict[str, Any]]] = {}
    for doc in docs:
        meta = doc.doc_metadata or {}
        service = str(meta.get("service") or "shared").strip().lower()
        chunks = (
            db.query(Chunk)
            .filter(Chunk.document_id == doc.id, Chunk.workspace_id == workspace_id)
            .order_by(Chunk.chunk_index.asc())
            .limit(4)
            .all()
        )
        for ch in chunks:
            for m in _METRIC_SPEC_RE.finditer(ch.content or ""):
                metric = m.group(1).lower()
                val = f"{m.group(2)}{(' ' + m.group(3)) if m.group(3) else ''}".strip()
                claims_by_key.setdefault((service, metric), []).append(
                    {
                        "document_id": doc.id,
                        "document_title": doc.title,
                        "chunk_id": ch.id,
                        "value": val,
                        "numeric": m.group(2),
                        "version": str(meta.get("version") or doc.source_version or "1.0"),
                        "is_superseded": bool(meta.get("is_superseded", False)),
                        "excerpt": (ch.content or "")[:360],
                    }
                )

    contradictions: List[Dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()
    for (service, metric), entries in claims_by_key.items():
        by_doc: Dict[str, Dict[str, Any]] = {}
        for e in entries:
            by_doc.setdefault(e["document_id"], e)
        doc_entries = list(by_doc.values())
        for i in range(len(doc_entries)):
            for j in range(i + 1, len(doc_entries)):
                a, b = doc_entries[i], doc_entries[j]
                if a["numeric"] == b["numeric"]:
                    continue
                pair_key = (service, metric, "|".join(sorted([a["document_id"], b["document_id"]])))
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                kind = (
                    "version_supersession"
                    if (a["is_superseded"] != b["is_superseded"])
                    else "active_conflict"
                )
                contradictions.append(
                    {
                        "id": f"c-{len(contradictions)+1}",
                        "service": service,
                        "metric": metric,
                        "kind": kind,
                        "severity": "high" if kind == "active_conflict" else "medium",
                        "summary": f"{service} '{metric}': {a['value']} ({a['document_title']}) vs {b['value']} ({b['document_title']})",
                        "source_a": a,
                        "source_b": b,
                    }
                )

    return {
        "workspace_id": workspace_id,
        "summary": {
            "total_conflicts": len(contradictions),
            "active_conflicts": sum(1 for c in contradictions if c["kind"] == "active_conflict"),
            "version_mismatches": sum(1 for c in contradictions if c["kind"] == "version_supersession"),
        },
        "contradictions": contradictions[:50],
    }
