"""Phase 4 Signature Incident Intelligence Workflows (all ACL-enforced, zero live external calls in offline mode)."""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.models.document import Chunk, Document
from backend.app.retrieval.filters import RetrievalFilters
from backend.app.retrieval.hybrid import hybrid_retriever
from backend.app.security.acl import UserACLContext, filter_accessible_documents

_REPLAY_LINE_RE = re.compile(
    r"(\d{1,2}:\d{2})\s*(?:UTC|IST)?\s*[—\-:]\s*(Trigger|Detection|Alert|Message|Decision|Escalation|Mitigation|Resolution)\s*:?\s*(.+)",
    re.IGNORECASE,
)

_EXPERT_RE = re.compile(
    r"(?:owner|author|responder|mitigated\s+by|resolved\s+by)\s*[:=]\s*([a-zA-Z0-9_.+@-]+)",
    re.IGNORECASE,
)

_COST_RATE_RE = re.compile(
    r"\$\s*(\d[\d,]*(?:\.\d+)?)\s*(?:k)?\s*(?:/\s*|per\s+)(min(?:ute)?|hr|hour)",
    re.IGNORECASE,
)


def _stage_to_kind(stage: str) -> str:
    s = stage.lower()
    if s in ("trigger", "detection", "alert"):
        return "alert"
    if s in ("escalation", "message"):
        return "message"
    if s == "decision":
        return "decision"
    if s == "mitigation":
        return "mitigation"
    return "resolution"


def _cite_from_hit(h) -> Dict[str, Any]:
    return {
        "document_id": h.chunk.document_id,
        "document_title": h.document_title,
        "chunk_id": h.chunk.id,
        "excerpt": (h.chunk.content or "")[:360],
        "is_superseded": h.is_superseded,
        "version": h.version,
        "score": round(h.score, 3),
    }


class SignatureService:
    """Implements EIP's 8 signature engineering intelligence workflows with strict evidence & ACL rules."""

    def _accessible_docs(self, workspace_id: str, user_acl: Optional[UserACLContext], db: Session) -> List[Document]:
        docs = (
            db.query(Document)
            .filter(Document.workspace_id == workspace_id, Document.is_deleted == False)  # noqa: E712
            .all()
        )
        return filter_accessible_documents(docs, user_acl)

    # 1. Incident Replay
    def incident_replay(
        self,
        *,
        workspace_id: str,
        document_id: Optional[str],
        query: Optional[str],
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        docs = self._accessible_docs(workspace_id, user_acl, db)
        if document_id:
            docs = [d for d in docs if d.id == document_id]
        elif query:
            ql = query.lower()
            scored = [d for d in docs if ql in (d.title or "").lower() or ql in str(d.doc_metadata or "").lower()]
            if scored:
                docs = scored

        frames: List[Dict[str, Any]] = []
        chosen_doc: Optional[Document] = None
        for doc in docs:
            chunks = (
                db.query(Chunk)
                .filter(Chunk.document_id == doc.id, Chunk.workspace_id == workspace_id)
                .order_by(Chunk.chunk_index.asc())
                .all()
            )
            doc_frames: List[Dict[str, Any]] = []
            for ch in chunks:
                for line in (ch.content or "").splitlines():
                    m = _REPLAY_LINE_RE.search(line)
                    if not m:
                        continue
                    hhmm, stage, desc = m.group(1), m.group(2), m.group(3).strip()
                    h, mn = hhmm.split(":")
                    mins = int(h) * 60 + int(mn)
                    doc_frames.append(
                        {
                            "id": f"{ch.id}:{hhmm}:{stage.lower()}",
                            "timestamp": f"{hhmm} UTC",
                            "minutes": mins,
                            "offset_minutes": 0,
                            "kind": _stage_to_kind(stage),
                            "stage": stage.lower(),
                            "summary": desc,
                            "citation": {
                                "document_id": doc.id,
                                "document_title": doc.title,
                                "chunk_id": ch.id,
                                "excerpt": (ch.content or "")[:360],
                                "is_superseded": bool((doc.doc_metadata or {}).get("is_superseded", False)),
                            },
                        }
                    )
            if doc_frames:
                chosen_doc = doc
                frames = doc_frames
                break

        frames.sort(key=lambda f: f["minutes"])
        if frames:
            t0 = frames[0]["minutes"]
            for idx, f in enumerate(frames):
                f["step"] = idx + 1
                f["offset_minutes"] = f["minutes"] - t0

        return {
            "document_id": chosen_doc.id if chosen_doc else None,
            "document_title": chosen_doc.title if chosen_doc else None,
            "total_duration_minutes": (frames[-1]["offset_minutes"] if frames else 0),
            "frames": frames,
        }

    # 2. Expert Finder
    def expert_finder(
        self,
        *,
        workspace_id: str,
        query: str,
        service: Optional[str],
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        filters = RetrievalFilters(service=service) if service else None
        hits = hybrid_retriever.retrieve(
            query=query or "incident mitigation runbook",
            workspace_id=workspace_id,
            top_k=12,
            db=db,
            filters=filters,
            user_acl=user_acl,
        )
        experts: Dict[str, Dict[str, Any]] = {}
        for h in hits:
            people: set[str] = set()
            owner = str((h.doc_metadata or {}).get("owner") or "").strip()
            if owner and owner.lower() not in ("unassigned", "unknown"):
                people.add(owner)
            for m in _EXPERT_RE.finditer(h.chunk.content or ""):
                cand = m.group(1).strip().rstrip(".,;")
                if cand and cand.lower() not in ("unassigned", "unknown"):
                    people.add(cand)
            for person in people:
                entry = experts.setdefault(
                    person,
                    {"person": person, "incident_count": 0, "services": set(), "citations": []},
                )
                entry["incident_count"] += 1
                if h.doc_metadata.get("service"):
                    entry["services"].add(str(h.doc_metadata["service"]))
                if len(entry["citations"]) < 3:
                    entry["citations"].append(_cite_from_hit(h))

        ranked = sorted(
            [
                {
                    "person": e["person"],
                    "incident_count": e["incident_count"],
                    "services": sorted(e["services"]),
                    "citations": e["citations"],
                }
                for e in experts.values()
            ],
            key=lambda x: x["incident_count"],
            reverse=True,
        )
        return {"query": query, "experts": ranked}

    # 3. War Room Mode
    def war_room_brief(
        self,
        *,
        workspace_id: str,
        incident_query: str,
        service: Optional[str],
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        hits = hybrid_retriever.retrieve(
            query=incident_query,
            workspace_id=workspace_id,
            top_k=6,
            db=db,
            filters=RetrievalFilters(service=service) if service else None,
            user_acl=user_acl,
        )
        runbook_hits = hybrid_retriever.retrieve(
            query=f"{incident_query} runbook mitigation procedure",
            workspace_id=workspace_id,
            top_k=4,
            db=db,
            filters=RetrievalFilters(service=service, doc_type="runbook") if service else RetrievalFilters(doc_type="runbook"),
            user_acl=user_acl,
        )
        replay = self.incident_replay(workspace_id=workspace_id, document_id=None, query=service or incident_query, user_acl=user_acl, db=db)
        experts = self.expert_finder(workspace_id=workspace_id, query=incident_query, service=service, user_acl=user_acl, db=db)

        likely_causes = []
        for idx, h in enumerate(hits[:4]):
            strength = "strong" if h.score >= 0.4 else ("partial" if h.score >= 0.2 else "weak")
            likely_causes.append(
                {
                    "rank": idx + 1,
                    "cause_summary": (h.chunk.content or "")[:220],
                    "evidence_strength": strength,
                    "citation": _cite_from_hit(h),
                }
            )

        if hits:
            facts = [f"Investigating symptoms matching '{incident_query}' based on {len(hits)} cited historical records."]
            for h in hits[:2]:
                facts.append(f"Relevant precedent in {h.document_title}: {(h.chunk.content or '')[:140]}")
            stakeholder_draft = (
                "Status Update (Internal/Stakeholder Draft — Cited Evidence Only):\n"
                + "\n".join(f"- {f}" for f in facts)
                + "\n- Confirmed Root Cause / ETA: Unknown until live telemetry verification completes."
            )
        else:
            stakeholder_draft = (
                "Status Update: Insufficient verified precedent in accessible documentation to state likely cause or ETA (Unknown)."
            )

        return {
            "incident_query": incident_query,
            "service": service,
            "auto_timeline": replay["frames"][:8],
            "similar_incidents": [_cite_from_hit(h) for h in hits[:4]],
            "likely_causes": likely_causes,
            "suggested_runbooks": [_cite_from_hit(h) for h in runbook_hits[:3]],
            "experts": experts["experts"][:5],
            "stakeholder_update_draft": stakeholder_draft,
        }

    # 4. Change Risk Radar (fixture/diff + GitHub synced docs, zero live calls)
    def change_risk_radar(
        self,
        *,
        workspace_id: str,
        change_title: str,
        diff_text: str,
        touched_files: List[str],
        service: Optional[str],
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        combined_query = f"{change_title} {service or ''} {' '.join(touched_files)} {diff_text[:400]}".strip()
        hits = hybrid_retriever.retrieve(
            query=combined_query or "database retry timeout deploy",
            workspace_id=workspace_id,
            top_k=6,
            db=db,
            filters=RetrievalFilters(service=service) if service else None,
            user_acl=user_acl,
        )
        stale_runbooks = [
            _cite_from_hit(h)
            for h in hits
            if (h.is_superseded or "runbook" in str(h.doc_metadata.get("doc_type", "")).lower())
        ]
        risk_tokens = {"max_connections", "pool", "timeout", "retry", "migration", "index", "auth", "jwks", "tls", "circuit"}
        diff_lower = (diff_text + " " + " ".join(touched_files) + " " + change_title).lower()
        matched_risk_areas = sorted([t for t in risk_tokens if t in diff_lower])

        raw_score = min(100, 15 + len(matched_risk_areas) * 14 + len(hits) * 7 + (12 if any(h.is_superseded for h in hits) else 0))
        if not hits and not matched_risk_areas:
            raw_score = 10
        tier = "critical" if raw_score >= 75 else ("high" if raw_score >= 55 else ("medium" if raw_score >= 30 else "low"))

        return {
            "change_title": change_title,
            "risk_score": raw_score,
            "risk_tier": tier,
            "touched_areas": matched_risk_areas or touched_files[:5],
            "similar_past_incidents": [_cite_from_hit(h) for h in hits[:4]],
            "stale_or_related_runbooks": stale_runbooks[:3],
            "risk_brief": (
                f"Risk {tier.upper()} ({raw_score}/100): touches {matched_risk_areas or ['general changes']}; "
                f"matched {len(hits)} historical precedent chunk(s)."
            ),
        }

    # 5. Pre-Mortem Generator
    def pre_mortem_generator(
        self,
        *,
        workspace_id: str,
        launch_description: str,
        service: Optional[str],
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        hits = hybrid_retriever.retrieve(
            query=launch_description,
            workspace_id=workspace_id,
            top_k=5,
            db=db,
            filters=RetrievalFilters(service=service) if service else None,
            user_acl=user_acl,
        )
        if not hits:
            return {
                "launch_description": launch_description,
                "status": "insufficient_precedent",
                "scenarios": [],
                "mitigation_checklist": ["No grounded historical precedent found in accessible docs; perform manual architecture review."],
            }
        scenarios = []
        checklist = []
        for idx, h in enumerate(hits[:4], start=1):
            scenarios.append(
                {
                    "id": f"pm-{idx}",
                    "scenario": f"Failure mode linked to {h.document_title}: {(h.chunk.content or '')[:200]}",
                    "likelihood": "high" if h.score >= 0.4 else "medium",
                    "citation": _cite_from_hit(h),
                }
            )
            checklist.append(f"Verify safeguard against precedent in {h.document_title} (chunk {h.chunk.chunk_index})")
        return {
            "launch_description": launch_description,
            "status": "grounded",
            "scenarios": scenarios,
            "mitigation_checklist": checklist,
        }

    # 6. Decision Ledger
    def decision_ledger(
        self,
        *,
        workspace_id: str,
        query: Optional[str],
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        docs = self._accessible_docs(workspace_id, user_acl, db)
        adrs = [
            d
            for d in docs
            if str((d.doc_metadata or {}).get("doc_type") or "").lower() == "adr"
            or "adr" in (d.title or "").lower()
            or "decision" in (d.title or "").lower()
        ]
        if query:
            ql = query.lower()
            adrs = [d for d in adrs if ql in (d.title or "").lower() or ql in str(d.doc_metadata or "").lower()]

        decisions = []
        for d in adrs:
            ch = db.query(Chunk).filter(Chunk.document_id == d.id).order_by(Chunk.chunk_index.asc()).first()
            txt = ch.content if ch else ""
            alt_m = re.search(r"Alternatives?(?:\s+Rejected)?\s*[:\-]\s*(.+)", txt, re.IGNORECASE)
            out_m = re.search(r"Outcome\s*[:\-]\s*(.+)", txt, re.IGNORECASE)
            ctx_m = re.search(r"(?:Context|Summary|Classification)\s*[:\-]\s*(.+)", txt, re.IGNORECASE)
            decisions.append(
                {
                    "document_id": d.id,
                    "title": d.title,
                    "service": (d.doc_metadata or {}).get("service") or "shared",
                    "context": ctx_m.group(1).strip() if ctx_m else txt[:180],
                    "alternatives_rejected": alt_m.group(1).strip() if alt_m else "Unknown (not documented)",
                    "outcome": out_m.group(1).strip() if out_m else "Unknown (not documented)",
                    "citation": {
                        "document_id": d.id,
                        "document_title": d.title,
                        "chunk_id": ch.id if ch else "",
                        "excerpt": txt[:360],
                        "is_superseded": bool((d.doc_metadata or {}).get("is_superseded", False)),
                    },
                }
            )
        return {"workspace_id": workspace_id, "decisions": decisions}

    # 7. Customer Impact Translator
    def customer_impact_translator(
        self,
        *,
        workspace_id: str,
        incident_query: str,
        audience: str,
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        hits = hybrid_retriever.retrieve(query=incident_query, workspace_id=workspace_id, top_k=4, db=db, user_acl=user_acl)
        if not hits:
            return {
                "audience": audience,
                "status": "insufficient_evidence",
                "confirmed_facts": [],
                "unknowns": [
                    "Affected customer workflows (Unknown — zero accessible evidence matched)",
                    "Root cause & remediation ETA (Unknown)",
                ],
                "draft_message": "We are actively investigating. Confirmed customer impact scope and ETA are currently Unknown.",
                "citations": [],
            }
        facts = [f"[{h.document_title}] {(h.chunk.content or '')[:180]}" for h in hits[:3]]
        prefix = {
            "support": "Support Team Brief (Cited Facts Only):",
            "sales": "Account / Sales Talking Points (Cited Facts Only):",
        }.get(audience.lower(), "Customer Update Draft (Cited Facts Only):")
        unknowns = ["Exact financial SLA credit eligibility unless contractually documented (Unknown)"]
        draft = (
            f"{prefix}\nWhat we know from verified incident records:\n"
            + "\n".join(f"- {f}" for f in facts)
            + "\nWhat remains Unknown:\n- Full customer-by-customer blast radius not explicitly named in cited logs."
        )
        return {
            "audience": audience,
            "status": "grounded",
            "confirmed_facts": facts,
            "unknowns": unknowns,
            "draft_message": draft,
            "citations": [_cite_from_hit(h) for h in hits[:3]],
        }

    # 8. Downtime Cost Estimator (strictly evidence-backed ranges, no fake precision)
    def downtime_cost_estimator(
        self,
        *,
        workspace_id: str,
        service: str,
        duration_minutes: int,
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        hits = hybrid_retriever.retrieve(
            query=f"{service} downtime cost revenue SLA credit per hour per minute",
            workspace_id=workspace_id,
            top_k=5,
            db=db,
            filters=RetrievalFilters(service=service) if service else None,
            user_acl=user_acl,
        )
        hourly_rates: List[float] = []
        matched_cites: List[Dict[str, Any]] = []
        for h in hits:
            for m in _COST_RATE_RE.finditer(h.chunk.content or ""):
                raw_num = float(m.group(1).replace(",", ""))
                if "k" in m.group(0).lower():
                    raw_num *= 1000.0
                unit = m.group(2).lower()
                per_hour = raw_num * 60.0 if unit.startswith("min") else raw_num
                hourly_rates.append(per_hour)
                matched_cites.append(_cite_from_hit(h))

        if not hourly_rates:
            return {
                "service": service,
                "duration_minutes": duration_minutes,
                "status": "no_evidence",
                "estimated_min_usd": None,
                "estimated_max_usd": None,
                "assumptions": ["No documented $/hour or $/minute service impact rate found in ACL-accessible documents."],
                "citations": [],
            }

        low_rate = min(hourly_rates) * 0.85
        high_rate = max(hourly_rates) * 1.15
        hours = duration_minutes / 60.0
        return {
            "service": service,
            "duration_minutes": duration_minutes,
            "status": "estimated_range",
            "estimated_min_usd": round(low_rate * hours, 2),
            "estimated_max_usd": round(high_rate * hours, 2),
            "assumptions": [
                f"Derived strictly from {len(hourly_rates)} cited hourly/minute rate observation(s) with +/-15% uncertainty band.",
                f"Linear scaling over {duration_minutes} minutes ({hours:.2f} hours).",
            ],
            "citations": matched_cites[:3],
        }


signature_service = SignatureService()
