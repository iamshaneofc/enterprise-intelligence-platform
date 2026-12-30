"""Phase 4 Visual Analytics Service: Risk Heatmap, Recurrence Radar, Action Tracker, Matrix & Executive Brief."""
from __future__ import annotations

import csv
import io
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.models.document import Chunk, Document
from backend.app.models.feedback import AnswerFeedback
from backend.app.models.phase4 import ActionItem, ExecutiveBriefShare
from backend.app.models.user import User
from backend.app.models.workspace import Workspace
from backend.app.retrieval.hybrid import hybrid_retriever
from backend.app.security.acl import UserACLContext, acl_allows_document, filter_accessible_documents
from backend.app.services.audit_service import record_audit_event
from backend.app.services.governance_service import governance_service

_ACTION_LINE_RE = re.compile(
    r"(?:Action(?:\s+Item)?|Follow-?up|TODO|\[ \])\s*[:\-]?\s*(.+)",
    re.IGNORECASE,
)
_OWNER_INLINE_RE = re.compile(r"(?:owner\s*[:=]\s*|\B@)([a-zA-Z0-9_.+-]+(?:@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)?)", re.IGNORECASE)
_DUE_INLINE_RE = re.compile(r"(?:due|by)\s*[:=]?\s*(\d{4}-\d{2}-\d{2})", re.IGNORECASE)

_CLUSTER_PATTERNS = [
    ("db_pool_exhaustion", "Database Connection Pool Saturation", re.compile(r"connection\s+pool|max_connections|pgbouncer|wait_timeout|wraparound", re.IGNORECASE)),
    ("retry_storm", "Retry Storm & Amplification", re.compile(r"retry\s+storm|backoff|retry\s+jitter|amplification|max_retries", re.IGNORECASE)),
    ("latency_timeout", "Upstream Latency & Circuit Breaker", re.compile(r"p95|p99|latency|timeout|504|circuit\s+break|envoy", re.IGNORECASE)),
    ("auth_tls_expiry", "TLS Certificate / Auth Token Expiry", re.compile(r"tls|certificate|jwks|oauth|revocation|hsm|expired", re.IGNORECASE)),
    ("index_migration", "Missing Index / Schema Migration", re.compile(r"sequential\s+scan|composite\s+index|migration|vacuum", re.IGNORECASE)),
]


def _doc_date(doc: Document) -> datetime:
    meta = doc.doc_metadata or {}
    for k in ("effective_date", "incident_date"):
        if meta.get(k):
            try:
                return datetime.fromisoformat(str(meta[k])[:10]).replace(tzinfo=timezone.utc)
            except Exception:
                pass
    dt = doc.updated_at or doc.created_at or datetime.now(timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _cite_from_chunk_row(doc: Document, ch_tuple: Optional[tuple[str, str]]) -> Optional[Dict[str, Any]]:
    if not ch_tuple:
        return None
    ch_id, ch_content = ch_tuple
    meta = doc.doc_metadata or {}
    return {
        "document_id": doc.id,
        "document_title": doc.title,
        "chunk_id": ch_id,
        "excerpt": (ch_content or "")[:340],
        "is_superseded": bool(meta.get("is_superseded", False)),
        "version": str(meta.get("version") or doc.source_version) if (meta.get("version") or doc.source_version) else None,
    }


def _batch_chunks_by_doc(
    workspace_id: str,
    doc_ids: List[str],
    db: Session,
) -> Dict[str, List[tuple[str, str, int]]]:
    """Fetch slim chunk tuples (id, content, chunk_index) in one query without loading embeddings."""
    if not doc_ids:
        return {}
    doc_set = set(doc_ids)
    rows = (
        db.query(Chunk.id, Chunk.document_id, Chunk.content, Chunk.chunk_index)
        .filter(Chunk.workspace_id == workspace_id)
        .order_by(Chunk.document_id.asc(), Chunk.chunk_index.asc())
        .all()
    )
    grouped: Dict[str, List[tuple[str, str, int]]] = {}
    for ch_id, doc_id, content, ch_idx in rows:
        if doc_id in doc_set:
            grouped.setdefault(doc_id, []).append((ch_id, content or "", int(ch_idx or 0)))
    return grouped


def _severity_weight(sev: Optional[str]) -> int:
    s = str(sev or "").upper()
    if "1" in s or "CRIT" in s:
        return 3
    if "2" in s or "HIGH" in s:
        return 2
    return 1


class VisualAnalyticsService:
    """Computes Phase 4 visuals exclusively over ACL-visible workspace evidence."""

    def _accessible_docs(self, workspace_id: str, user_acl: Optional[UserACLContext], db: Session) -> List[Document]:
        docs = (
            db.query(Document)
            .filter(Document.workspace_id == workspace_id, Document.is_deleted == False)  # noqa: E712
            .all()
        )
        return filter_accessible_documents(docs, user_acl)

    def service_risk_heatmap(
        self,
        *,
        workspace_id: str,
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        docs = self._accessible_docs(workspace_id, user_acl, db)
        now = datetime.now(timezone.utc)
        weeks: set[str] = set()
        grid: Dict[str, Dict[str, Dict[str, Any]]] = {}

        incident_docs: List[Document] = []
        for doc in docs:
            meta = doc.doc_metadata or {}
            doc_type = str(meta.get("doc_type") or "").lower()
            is_incident = bool(meta.get("severity")) or doc_type in ("postmortem", "incident_thread") or "inc" in (doc.title or "").lower()
            if is_incident:
                incident_docs.append(doc)

        chunks_map = _batch_chunks_by_doc(workspace_id, [d.id for d in incident_docs], db)

        for doc in incident_docs:
            meta = doc.doc_metadata or {}
            service = str(meta.get("service") or "shared-platform").strip()
            dt = _doc_date(doc)
            iso_yr, iso_wk, _ = dt.isocalendar()
            week_key = f"{iso_yr}-W{iso_wk:02d}"
            weeks.add(week_key)

            age_days = max(0, (now - dt).days)
            recency_mult = 1.5 if age_days <= 14 else (1.2 if age_days <= 45 else 0.8)
            sev_w = _severity_weight(meta.get("severity"))
            cell_score = round(sev_w * recency_mult, 2)

            cell = grid.setdefault(service, {}).setdefault(
                week_key,
                {"incident_count": 0, "risk_score": 0.0, "max_severity": "SEV-3", "citations": []},
            )
            cell["incident_count"] += 1
            cell["risk_score"] = round(cell["risk_score"] + cell_score, 2)
            if sev_w >= _severity_weight(cell["max_severity"]):
                cell["max_severity"] = str(meta.get("severity") or "SEV-2")
            doc_chunks = chunks_map.get(doc.id)
            if doc_chunks:
                ch_id, ch_content, _ = doc_chunks[0]
                cite = _cite_from_chunk_row(doc, (ch_id, ch_content))
                if cite:
                    cell["citations"].append(cite)

        sorted_weeks = sorted(weeks)[-8:]
        services_out = []
        for svc in sorted(grid.keys()):
            svc_total = sum(c["risk_score"] for c in grid[svc].values())
            services_out.append(
                {
                    "service": svc,
                    "total_risk": round(svc_total, 2),
                    "total_incidents": sum(c["incident_count"] for c in grid[svc].values()),
                    "weeks": {wk: grid[svc].get(wk) for wk in sorted_weeks},
                }
            )
        services_out.sort(key=lambda r: r["total_risk"], reverse=True)
        return {
            "workspace_id": workspace_id,
            "weeks": sorted_weeks,
            "services": services_out,
            "summary": {
                "services_tracked": len(services_out),
                "total_incidents": sum(s["total_incidents"] for s in services_out),
                "hottest_service": services_out[0]["service"] if services_out else None,
            },
        }

    def recurrence_radar(
        self,
        *,
        workspace_id: str,
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        docs = self._accessible_docs(workspace_id, user_acl, db)
        chunks_map = _batch_chunks_by_doc(workspace_id, [d.id for d in docs], db)
        clusters: Dict[str, Dict[str, Any]] = {}

        for doc in docs:
            chunks = (chunks_map.get(doc.id) or [])[:4]
            full_text = "\n".join(c[1] for c in chunks)
            if not full_text.strip():
                continue
            meta = doc.doc_metadata or {}
            service = str(meta.get("service") or "shared")
            for cid, label, pat in _CLUSTER_PATTERNS:
                if pat.search(full_text):
                    bucket = clusters.setdefault(
                        cid,
                        {
                            "cluster_id": cid,
                            "root_cause": label,
                            "count": 0,
                            "services": set(),
                            "examples": [],
                        },
                    )
                    bucket["count"] += 1
                    bucket["services"].add(service)
                    if len(bucket["examples"]) < 5:
                        bucket["examples"].append(
                            {
                                "document_id": doc.id,
                                "document_title": doc.title,
                                "chunk_id": chunks[0][0],
                                "service": service,
                                "severity": meta.get("severity") or "SEV-2",
                                "excerpt": chunks[0][1][:320],
                                "is_superseded": bool(meta.get("is_superseded", False)),
                            }
                        )

        ranked = sorted(
            [
                {
                    **c,
                    "services": sorted(c["services"]),
                    "is_repeat": c["count"] >= 2,
                }
                for c in clusters.values()
            ],
            key=lambda x: x["count"],
            reverse=True,
        )
        return {
            "workspace_id": workspace_id,
            "clusters": ranked,
            "summary": {
                "total_clusters": len(ranked),
                "repeat_patterns": sum(1 for c in ranked if c["is_repeat"]),
                "top_root_cause": ranked[0]["root_cause"] if ranked else None,
            },
        }

    def sync_and_list_actions(
        self,
        *,
        workspace_id: str,
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        docs = self._accessible_docs(workspace_id, user_acl, db)
        accessible_ids = {d.id for d in docs}
        now_date = datetime.now(timezone.utc).date().isoformat()

        existing_actions = (
            db.query(ActionItem)
            .filter(ActionItem.workspace_id == workspace_id)
            .all()
        )
        existing_keys = {(a.document_id, a.title[:180]) for a in existing_actions}

        chunks_map = _batch_chunks_by_doc(workspace_id, [d.id for d in docs], db)
        created_any = False
        for doc in docs:
            meta = doc.doc_metadata or {}
            default_owner = str(meta.get("owner") or "").strip() or None
            default_due = (
                (_doc_date(doc) + timedelta(days=14)).date().isoformat()
            )
            chunks = chunks_map.get(doc.id) or []
            for ch_id, ch_content, _ in chunks:
                for line in ch_content.splitlines():
                    m = _ACTION_LINE_RE.search(line)
                    if not m:
                        continue
                    raw_title = m.group(1).strip().lstrip("-* ").strip()
                    if len(raw_title) < 6:
                        continue
                    key = (doc.id, raw_title[:180])
                    if key in existing_keys:
                        continue
                    existing_keys.add(key)
                    om = _OWNER_INLINE_RE.search(line)
                    dm = _DUE_INLINE_RE.search(line)
                    db.add(
                        ActionItem(
                            workspace_id=workspace_id,
                            document_id=doc.id,
                            chunk_id=ch_id,
                            service=str(meta.get("service") or "shared"),
                            title=raw_title[:400],
                            owner=(om.group(1) if om else default_owner),
                            due_date=(dm.group(1) if dm else default_due),
                            status="open",
                            excerpt=ch_content[:320],
                        )
                    )
                    created_any = True
        if created_any:
            db.commit()

        # Re-query STRICTLY filtered by accessible document IDs so restricted doc actions never leak
        visible_actions = (
            db.query(ActionItem)
            .filter(ActionItem.workspace_id == workspace_id, ActionItem.document_id.in_(list(accessible_ids)))
            .order_by(ActionItem.created_at.desc())
            .all()
            if accessible_ids
            else []
        )
        doc_titles = {d.id: d.title for d in docs}
        items_out = []
        for a in visible_actions:
            is_overdue = bool(a.due_date and a.due_date < now_date and a.status != "done")
            items_out.append(
                {
                    "id": a.id,
                    "document_id": a.document_id,
                    "document_title": doc_titles.get(a.document_id, "Document"),
                    "chunk_id": a.chunk_id,
                    "service": a.service,
                    "title": a.title,
                    "owner": a.owner or "Unassigned",
                    "due_date": a.due_date,
                    "status": a.status,
                    "is_overdue": is_overdue,
                    "excerpt": a.excerpt or a.title,
                }
            )
        return {
            "workspace_id": workspace_id,
            "summary": {
                "total": len(items_out),
                "open": sum(1 for i in items_out if i["status"] == "open"),
                "in_progress": sum(1 for i in items_out if i["status"] == "in_progress"),
                "done": sum(1 for i in items_out if i["status"] == "done"),
                "overdue": sum(1 for i in items_out if i["is_overdue"]),
            },
            "actions": items_out,
        }

    def update_action_status(
        self,
        *,
        workspace_id: str,
        action_id: str,
        status_val: str,
        owner: Optional[str],
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        if status_val not in ("open", "in_progress", "done"):
            raise ValueError("Invalid action status; allowed: open, in_progress, done")
        row = db.query(ActionItem).filter(ActionItem.id == action_id, ActionItem.workspace_id == workspace_id).first()
        if not row:
            raise LookupError("Action item not found")
        doc = db.query(Document).filter(Document.id == row.document_id).first()
        if not doc or not acl_allows_document(doc, user_acl):
            raise PermissionError("Access denied by source document ACL")
        row.status = status_val
        if owner is not None:
            row.owner = owner.strip() or None
        db.commit()
        db.refresh(row)
        return {"id": row.id, "status": row.status, "owner": row.owner or "Unassigned"}

    def comparison_matrix(
        self,
        *,
        workspace_id: str,
        document_ids: List[str],
        questions: List[str],
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        docs = (
            db.query(Document)
            .filter(Document.workspace_id == workspace_id, Document.id.in_(document_ids), Document.is_deleted == False)  # noqa: E712
            .all()
            if document_ids
            else self._accessible_docs(workspace_id, user_acl, db)[:4]
        )
        allowed_docs = filter_accessible_documents(docs, user_acl)
        clean_questions = [q.strip() for q in questions if q and q.strip()][:8]

        rows: List[Dict[str, Any]] = []
        for q in clean_questions:
            cells: Dict[str, Any] = {}
            for doc in allowed_docs:
                hits = hybrid_retriever.retrieve(
                    query=q,
                    workspace_id=workspace_id,
                    top_k=2,
                    mode="hybrid",
                    db=db,
                    document_id=doc.id,
                    user_acl=user_acl,
                )
                # Verify meaningful lexical/hybrid evidence overlap
                q_terms = {t for t in re.findall(r"[a-zA-Z0-9_-]{3,}", q.lower())}
                best = hits[0] if hits else None
                best_txt = (best.chunk.content or "") if best else ""
                overlap = len(q_terms & {t for t in re.findall(r"[a-zA-Z0-9_-]{3,}", best_txt.lower())}) / max(len(q_terms), 1) if best else 0.0
                if best and overlap >= 0.2:
                    cells[doc.id] = {
                        "has_evidence": True,
                        "answer": best_txt[:220],
                        "score": round(best.score, 3),
                        "citation": {
                            "document_id": doc.id,
                            "document_title": doc.title,
                            "chunk_id": best.chunk.id,
                            "excerpt": best_txt[:360],
                            "is_superseded": best.is_superseded,
                            "version": best.version,
                        },
                    }
                else:
                    cells[doc.id] = {
                        "has_evidence": False,
                        "answer": "no_evidence",
                        "score": 0.0,
                        "citation": None,
                    }
            rows.append({"question": q, "cells": cells})

        return {
            "workspace_id": workspace_id,
            "documents": [{"id": d.id, "title": d.title} for d in allowed_docs],
            "rows": rows,
        }

    def export_matrix(self, matrix: Dict[str, Any], fmt: str = "markdown") -> str:
        docs = matrix.get("documents", [])
        rows = matrix.get("rows", [])
        if fmt == "csv":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["Question"] + [d["title"] for d in docs])
            for r in rows:
                writer.writerow([r["question"]] + [r["cells"][d["id"]]["answer"].replace("\n", " ") for d in docs])
            return buf.getvalue()

        lines = ["| Question | " + " | ".join(d["title"] for d in docs) + " |"]
        lines.append("| --- | " + " | ".join("---" for _ in docs) + " |")
        for r in rows:
            vals = [r["cells"][d["id"]]["answer"].replace("\n", " ").replace("|", "/") for d in docs]
            lines.append(f"| {r['question']} | " + " | ".join(vals) + " |")
        return "\n".join(lines)

    def executive_brief(
        self,
        *,
        workspace: Workspace,
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        heatmap = self.service_risk_heatmap(workspace_id=workspace.id, user_acl=user_acl, db=db)
        radar = self.recurrence_radar(workspace_id=workspace.id, user_acl=user_acl, db=db)
        actions = self.sync_and_list_actions(workspace_id=workspace.id, user_acl=user_acl, db=db)
        freshness = governance_service.compute_freshness_report(workspace=workspace, user_acl=user_acl, db=db)

        unanswered = (
            db.query(AnswerFeedback)
            .filter(AnswerFeedback.workspace_id == workspace.id, AnswerFeedback.rating == "not_helpful")
            .order_by(AnswerFeedback.created_at.desc())
            .limit(8)
            .all()
        )
        # Estimate MTTR strictly from accessible incident timelines that contain both trigger & resolution timestamps
        mttr_samples: List[int] = []
        time_re = re.compile(r"(\d{1,2}):(\d{2})\s*(?:UTC|IST)?\s*[—\-:]\s*(Trigger|Resolution)", re.IGNORECASE)
        acc_docs = self._accessible_docs(workspace.id, user_acl, db)
        chunks_map = _batch_chunks_by_doc(workspace.id, [d.id for d in acc_docs], db)
        for doc in acc_docs:
            chunks = chunks_map.get(doc.id) or []
            trig, res = None, None
            for _, ch_content, _ in chunks:
                for m in time_re.finditer(ch_content):
                    mins = int(m.group(1)) * 60 + int(m.group(2))
                    if m.group(3).lower() == "trigger" and trig is None:
                        trig = mins
                    elif m.group(3).lower() == "resolution":
                        res = mins
            if trig is not None and res is not None and res >= trig:
                mttr_samples.append(res - trig)

        avg_mttr = round(sum(mttr_samples) / len(mttr_samples), 1) if mttr_samples else None
        return {
            "workspace_id": workspace.id,
            "workspace_name": workspace.name,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "top_risks": heatmap["services"][:5],
            "repeat_incidents": radar["clusters"][:5],
            "mttr_trend": {
                "avg_minutes": avg_mttr,
                "sample_count": len(mttr_samples),
                "status": "cited" if avg_mttr is not None else "insufficient_timeline_data",
            },
            "overdue_actions": [a for a in actions["actions"] if a["is_overdue"]][:10],
            "stale_docs": [a for a in freshness["alerts"]][:10],
            "unanswered_questions": [
                {"id": u.id, "question": u.question, "reason": u.reason}
                for u in unanswered
            ],
        }

    def create_brief_share(
        self,
        *,
        workspace: Workspace,
        user: User,
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        brief = self.executive_brief(workspace=workspace, user_acl=user_acl, db=db)
        token = secrets.token_urlsafe(24)
        row = ExecutiveBriefShare(
            workspace_id=workspace.id,
            share_token=token,
            title=f"{workspace.name} — Weekly Executive Brief",
            brief_json=brief,
            created_by=user.email,
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        record_audit_event(
            db,
            workspace_id=workspace.id,
            user_id=user.id,
            user_email=user.email,
            action="executive_brief_shared",
            metadata={"share_id": row.id},
        )
        return {
            "share_token": token,
            "share_path": f"/api/v1/public/briefs/{token}",
            "expires_at": row.expires_at.isoformat() if row.expires_at else None,
            "brief": brief,
        }


visual_analytics_service = VisualAnalyticsService()
