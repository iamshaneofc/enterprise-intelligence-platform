"""Phase 3 Governance Service: Freshness SLA & Ownership, Retention, Residency, and Tenant Export/Delete."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.document_processing.storage import storage_manager
from backend.app.models.audit import AuditLog
from backend.app.models.connector import ConnectorConnection, ConnectorSyncRun
from backend.app.models.conversation import Conversation
from backend.app.models.document import Chunk, Document
from backend.app.models.feedback import AnswerFeedback
from backend.app.models.governance import FreshnessReview, IngestionJob, IngestionManifest
from backend.app.models.user import User
from backend.app.models.workspace import Workspace
from backend.app.security.acl import UserACLContext, filter_accessible_documents
from backend.app.services.audit_service import record_audit_event

VALID_RESIDENCIES = {"us-east-local", "eu-central-local", "ap-south-local"}


def _parse_doc_date(doc: Document) -> datetime:
    meta = doc.doc_metadata or {}
    for key in ("effective_date", "incident_date"):
        val = meta.get(key)
        if val:
            try:
                dt = datetime.fromisoformat(str(val)[:10])
                return dt.replace(tzinfo=timezone.utc)
            except Exception:
                pass
    dt = doc.updated_at or doc.created_at or datetime.now(timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class GovernanceService:
    """Manages freshness ownership alerts, retention purging, data residency, and tenant portability."""

    def get_policies(self, workspace: Workspace) -> Dict[str, Any]:
        return {
            "workspace_id": workspace.id,
            "workspace_slug": workspace.slug,
            "retention_days": workspace.retention_days,
            "data_residency": workspace.data_residency,
            "valid_residencies": sorted(VALID_RESIDENCIES),
            "freshness_sla_days": workspace.freshness_sla_days,
            "dlp_enabled": bool(workspace.dlp_enabled),
        }

    def update_policies(
        self,
        *,
        workspace: Workspace,
        user: User,
        db: Session,
        retention_days: Optional[int] = None,
        data_residency: Optional[str] = None,
        freshness_sla_days: Optional[int] = None,
        dlp_enabled: Optional[bool] = None,
    ) -> Dict[str, Any]:
        if data_residency is not None:
            if data_residency not in VALID_RESIDENCIES:
                raise ValueError(f"Invalid data residency '{data_residency}'. Allowed: {sorted(VALID_RESIDENCIES)}")
            workspace.data_residency = data_residency
        if retention_days is not None:
            if retention_days < 1:
                raise ValueError("retention_days must be >= 1")
            workspace.retention_days = retention_days
        if freshness_sla_days is not None:
            if freshness_sla_days < 1:
                raise ValueError("freshness_sla_days must be >= 1")
            workspace.freshness_sla_days = freshness_sla_days
        if dlp_enabled is not None:
            workspace.dlp_enabled = dlp_enabled

        db.commit()
        db.refresh(workspace)
        policies = self.get_policies(workspace)
        record_audit_event(
            db,
            workspace_id=workspace.id,
            user_id=user.id,
            user_email=user.email,
            action="governance_policy_update",
            metadata=policies,
        )
        return policies

    def compute_freshness_report(
        self,
        *,
        workspace: Workspace,
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        sla = max(1, int(workspace.freshness_sla_days or 90))
        all_docs = (
            db.query(Document)
            .filter(Document.workspace_id == workspace.id, Document.is_deleted == False)  # noqa: E712
            .all()
        )
        visible_docs = filter_accessible_documents(all_docs, user_acl)

        latest_reviews: Dict[str, FreshnessReview] = {}
        for rev in (
            db.query(FreshnessReview)
            .filter(FreshnessReview.workspace_id == workspace.id)
            .order_by(FreshnessReview.reviewed_at.desc())
            .all()
        ):
            latest_reviews.setdefault(rev.document_id, rev)

        items: List[Dict[str, Any]] = []
        alerts: List[Dict[str, Any]] = []
        for doc in visible_docs:
            meta = doc.doc_metadata or {}
            owner = str(meta.get("owner") or "").strip() or None
            is_superseded = bool(meta.get("is_superseded", False))
            doc_dt = _parse_doc_date(doc)
            age_days = max(0, (now - doc_dt).days)
            days_until_stale = sla - age_days

            rev = latest_reviews.get(doc.id)
            reviewed_recently = False
            if rev:
                rev_dt = rev.reviewed_at if rev.reviewed_at.tzinfo else rev.reviewed_at.replace(tzinfo=timezone.utc)
                reviewed_recently = (now - rev_dt).days <= 30

            if is_superseded:
                status = "superseded"
            elif age_days > sla and not reviewed_recently:
                status = "stale"
            elif days_until_stale <= max(7, int(sla * 0.2)) and not reviewed_recently:
                status = "expiring_soon"
            else:
                status = "healthy"

            entry = {
                "document_id": doc.id,
                "title": doc.title,
                "owner": owner,
                "owner_missing": owner is None,
                "service": meta.get("service"),
                "version": meta.get("version") or doc.source_version,
                "effective_date": doc_dt.date().isoformat(),
                "age_days": age_days,
                "days_until_stale": days_until_stale,
                "status": status,
                "last_reviewed_at": rev.reviewed_at.isoformat() if rev else None,
            }
            items.append(entry)
            if status in ("stale", "expiring_soon") or owner is None:
                alerts.append(
                    {
                        "document_id": doc.id,
                        "title": doc.title,
                        "owner": owner or "UNASSIGNED",
                        "severity": "high" if status == "stale" or owner is None else "medium",
                        "reason": (
                            "Missing content owner"
                            if owner is None and status == "healthy"
                            else f"Document is {status} ({age_days}d old vs {sla}d SLA)"
                        ),
                    }
                )

        return {
            "workspace_id": workspace.id,
            "freshness_sla_days": sla,
            "counts": {
                "total": len(items),
                "healthy": sum(1 for i in items if i["status"] == "healthy"),
                "expiring_soon": sum(1 for i in items if i["status"] == "expiring_soon"),
                "stale": sum(1 for i in items if i["status"] == "stale"),
                "superseded": sum(1 for i in items if i["status"] == "superseded"),
                "missing_owner": sum(1 for i in items if i["owner_missing"]),
            },
            "alerts": alerts,
            "documents": items,
        }

    def acknowledge_freshness(
        self,
        *,
        workspace_id: str,
        document_id: str,
        user: User,
        notes: Optional[str],
        db: Session,
    ) -> Dict[str, Any]:
        doc = db.query(Document).filter(Document.id == document_id, Document.workspace_id == workspace_id).first()
        if not doc or doc.is_deleted:
            raise ValueError("Document not found")
        rev = FreshnessReview(
            workspace_id=workspace_id,
            document_id=document_id,
            owner_email=user.email,
            status="acknowledged",
            notes=notes,
        )
        db.add(rev)
        db.commit()
        db.refresh(rev)
        record_audit_event(
            db,
            workspace_id=workspace_id,
            user_id=user.id,
            user_email=user.email,
            action="freshness_reviewed",
            accessed_document_ids=[document_id],
            metadata={"review_id": rev.id, "notes": notes},
        )
        return {"review_id": rev.id, "document_id": document_id, "reviewed_at": rev.reviewed_at.isoformat()}

    def enforce_retention(
        self,
        *,
        workspace: Workspace,
        user: User,
        db: Session,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        now = datetime.now(timezone.utc)
        cutoff = now - timedelta(days=max(1, int(workspace.retention_days or 365)))
        docs = (
            db.query(Document)
            .filter(Document.workspace_id == workspace.id, Document.is_deleted == False)  # noqa: E712
            .all()
        )
        expired_docs = [d for d in docs if _parse_doc_date(d) < cutoff]
        purged_ids: List[str] = []
        if not dry_run:
            for d in expired_docs:
                storage_manager.delete_document(d.file_path)
                db.query(Chunk).filter(Chunk.document_id == d.id).delete()
                d.is_deleted = True
                d.status = "deleted"
                d.chunk_count = 0
                purged_ids.append(d.id)
            db.commit()
            record_audit_event(
                db,
                workspace_id=workspace.id,
                user_id=user.id,
                user_email=user.email,
                action="retention_enforce",
                metadata={
                    "retention_days": workspace.retention_days,
                    "cutoff": cutoff.isoformat(),
                    "purged_count": len(purged_ids),
                    "purged_document_ids": purged_ids,
                },
            )
        return {
            "dry_run": dry_run,
            "retention_days": workspace.retention_days,
            "cutoff_date": cutoff.date().isoformat(),
            "expired_count": len(expired_docs),
            "purged_document_ids": purged_ids if not dry_run else [d.id for d in expired_docs],
        }

    def export_tenant_data(
        self,
        *,
        workspace: Workspace,
        user: User,
        user_acl: Optional[UserACLContext],
        db: Session,
    ) -> Dict[str, Any]:
        docs = filter_accessible_documents(
            db.query(Document).filter(Document.workspace_id == workspace.id, Document.is_deleted == False).all(),  # noqa: E712
            user_acl,
        )
        doc_ids = {d.id for d in docs}
        chunks = db.query(Chunk).filter(Chunk.workspace_id == workspace.id, Chunk.document_id.in_(list(doc_ids))).all() if doc_ids else []
        manifests = db.query(IngestionManifest).filter(IngestionManifest.workspace_id == workspace.id).all()
        feedback = db.query(AnswerFeedback).filter(AnswerFeedback.workspace_id == workspace.id).all()

        record_audit_event(
            db,
            workspace_id=workspace.id,
            user_id=user.id,
            user_email=user.email,
            action="tenant_data_export",
            accessed_document_ids=list(doc_ids),
            metadata={"data_residency": workspace.data_residency, "doc_count": len(docs)},
        )
        return {
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "workspace": self.get_policies(workspace),
            "documents": [
                {
                    "id": d.id,
                    "title": d.title,
                    "filename": d.filename,
                    "file_hash": d.file_hash,
                    "acl_visibility": d.acl_visibility,
                    "doc_metadata": d.doc_metadata,
                }
                for d in docs
            ],
            "chunks_count": len(chunks),
            "ingestion_manifests": [
                {"id": m.id, "run_type": m.run_type, "total_items": m.total_items, "dlp_redactions": m.dlp_redactions}
                for m in manifests
            ],
            "feedback_count": len(feedback),
        }

    def delete_tenant_data(
        self,
        *,
        workspace: Workspace,
        user: User,
        confirm_slug: str,
        db: Session,
    ) -> Dict[str, Any]:
        if confirm_slug != workspace.slug:
            raise ValueError(f"Confirmation slug '{confirm_slug}' does not match workspace slug '{workspace.slug}'")

        docs = db.query(Document).filter(Document.workspace_id == workspace.id).all()
        for d in docs:
            storage_manager.delete_document(d.file_path)

        deleted_chunks = db.query(Chunk).filter(Chunk.workspace_id == workspace.id).delete()
        deleted_docs = db.query(Document).filter(Document.workspace_id == workspace.id).delete()
        db.query(FreshnessReview).filter(FreshnessReview.workspace_id == workspace.id).delete()
        db.query(IngestionJob).filter(IngestionJob.workspace_id == workspace.id).delete()
        db.query(IngestionManifest).filter(IngestionManifest.workspace_id == workspace.id).delete()
        db.query(ConnectorSyncRun).filter(ConnectorSyncRun.workspace_id == workspace.id).delete()
        db.query(ConnectorConnection).filter(ConnectorConnection.workspace_id == workspace.id).delete()
        db.query(Conversation).filter(Conversation.workspace_id == workspace.id).delete()
        db.query(AnswerFeedback).filter(AnswerFeedback.workspace_id == workspace.id).delete()
        db.commit()

        record_audit_event(
            db,
            workspace_id=workspace.id,
            user_id=user.id,
            user_email=user.email,
            action="tenant_data_deleted",
            metadata={"deleted_documents": deleted_docs, "deleted_chunks": deleted_chunks},
        )
        return {
            "workspace_id": workspace.id,
            "workspace_slug": workspace.slug,
            "deleted_documents": deleted_docs,
            "deleted_chunks": deleted_chunks,
            "status": "wiped",
        }


governance_service = GovernanceService()
