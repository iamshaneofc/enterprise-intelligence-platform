"""Phase 3 async/queued ingestion service with retries, dead-letter queue, and per-run manifests."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.document_processing.storage import storage_manager
from backend.app.models.governance import IngestionJob, IngestionManifest
from backend.app.models.user import User
from backend.app.services.audit_service import record_audit_event
from backend.app.services.document_service import document_service


class IngestionQueueService:
    """SQL-backed job queue with retries, dead-letter isolation, DLP telemetry, and run manifests."""

    def enqueue_batch(
        self,
        *,
        workspace_id: str,
        user: User,
        items: List[Dict[str, Any]],
        db: Session,
        run_type: str = "async_batch",
        process_immediately: bool = True,
    ) -> Dict[str, Any]:
        manifest = IngestionManifest(
            workspace_id=workspace_id,
            run_type=run_type,
            total_items=len(items),
            manifest_json={"files": [it.get("filename", "unnamed.txt") for it in items]},
        )
        db.add(manifest)
        db.flush()

        jobs: List[IngestionJob] = []
        max_attempts = int(getattr(settings, "INGESTION_MAX_RETRIES", 3))
        for item in items:
            raw_text = str(item.get("content") or "")
            raw_bytes = raw_text.encode("utf-8")
            job = IngestionJob(
                workspace_id=workspace_id,
                user_id=user.id,
                manifest_id=manifest.id,
                filename=item.get("filename") or "queued_doc.md",
                file_hash=storage_manager.calculate_sha256(raw_bytes),
                status="queued",
                attempt_count=0,
                max_attempts=int(item.get("max_attempts") or max_attempts),
                payload_text=raw_text,
                metadata_json={
                    "extra_metadata": item.get("metadata") or {},
                    "fail_until_attempt": int(item.get("fail_until_attempt") or 0),
                    "always_fail": bool(item.get("always_fail", False)),
                },
            )
            db.add(job)
            jobs.append(job)

        db.commit()
        for j in jobs:
            db.refresh(j)

        if process_immediately:
            for j in jobs:
                self._run_until_terminal(j, user.id, db)

        self._refresh_manifest(manifest, db)
        record_audit_event(
            db,
            workspace_id=workspace_id,
            user_id=user.id,
            user_email=user.email,
            action="ingestion_batch_run",
            accessed_document_ids=[j.document_id for j in jobs if j.document_id],
            metadata={
                "manifest_id": manifest.id,
                "total": manifest.total_items,
                "succeeded": manifest.succeeded_items,
                "dead_letter": manifest.dead_letter_items,
                "dlp_redactions": manifest.dlp_redactions,
            },
        )
        return {"manifest": self._serialize_manifest(manifest), "jobs": [self._serialize_job(j) for j in jobs]}

    def _run_until_terminal(self, job: IngestionJob, user_id: str, db: Session) -> None:
        while job.status in ("queued", "retrying") and job.attempt_count < job.max_attempts:
            self.execute_attempt(job, user_id=user_id, db=db)

    def execute_attempt(self, job: IngestionJob, *, user_id: str, db: Session) -> IngestionJob:
        job.status = "running"
        job.attempt_count += 1
        db.commit()

        meta = dict(job.metadata_json or {})
        try:
            if meta.get("always_fail") or job.attempt_count <= int(meta.get("fail_until_attempt") or 0):
                raise RuntimeError(f"Simulated ingestion failure at attempt {job.attempt_count}")
            if not (job.payload_text or "").strip():
                raise ValueError("Empty queued payload cannot be indexed")

            doc = document_service.upload_and_process(
                workspace_id=job.workspace_id,
                user_id=user_id,
                filename=job.filename,
                content=(job.payload_text or "").encode("utf-8"),
                db=db,
                extra_metadata=meta.get("extra_metadata") or {},
            )
            doc_meta = doc.doc_metadata or {}
            job.document_id = doc.id
            job.dlp_findings_count = int(doc_meta.get("dlp_findings_count") or 0)
            job.dlp_redacted_types = list(doc_meta.get("dlp_redacted_types") or [])
            job.status = "completed"
            job.error_message = None
            job.finished_at = datetime.now(timezone.utc)
        except Exception as exc:
            job.error_message = str(exc)
            if job.attempt_count >= job.max_attempts:
                job.status = "dead_letter"
                job.finished_at = datetime.now(timezone.utc)
            else:
                job.status = "retrying"
        db.commit()
        db.refresh(job)
        return job

    def retry_dead_letter_job(
        self,
        *,
        workspace_id: str,
        job_id: str,
        user: User,
        db: Session,
        clear_simulated_failure: bool = True,
        override_content: Optional[str] = None,
    ) -> Dict[str, Any]:
        job = (
            db.query(IngestionJob)
            .filter(IngestionJob.id == job_id, IngestionJob.workspace_id == workspace_id)
            .first()
        )
        if not job:
            raise ValueError(f"Ingestion job {job_id} not found")

        meta = dict(job.metadata_json or {})
        if clear_simulated_failure:
            meta["always_fail"] = False
            meta["fail_until_attempt"] = 0
        if override_content is not None:
            job.payload_text = override_content
        job.metadata_json = meta
        job.attempt_count = 0
        job.status = "queued"
        job.error_message = None
        job.finished_at = None
        db.commit()

        self._run_until_terminal(job, user.id, db)
        if job.manifest_id:
            manifest = db.query(IngestionManifest).filter(IngestionManifest.id == job.manifest_id).first()
            if manifest:
                self._refresh_manifest(manifest, db)

        record_audit_event(
            db,
            workspace_id=workspace_id,
            user_id=user.id,
            user_email=user.email,
            action="ingestion_job_retried",
            accessed_document_ids=[job.document_id] if job.document_id else [],
            metadata={"job_id": job.id, "status": job.status},
        )
        return self._serialize_job(job)

    def _refresh_manifest(self, manifest: IngestionManifest, db: Session) -> None:
        jobs = db.query(IngestionJob).filter(IngestionJob.manifest_id == manifest.id).all()
        manifest.total_items = len(jobs)
        manifest.succeeded_items = sum(1 for j in jobs if j.status == "completed")
        manifest.dead_letter_items = sum(1 for j in jobs if j.status == "dead_letter")
        manifest.failed_items = sum(1 for j in jobs if j.status in ("dead_letter", "retrying"))
        manifest.dlp_redactions = sum(int(j.dlp_findings_count or 0) for j in jobs)
        manifest.manifest_json = {
            "job_ids": [j.id for j in jobs],
            "doc_hashes": [j.file_hash for j in jobs],
            "completed_document_ids": [j.document_id for j in jobs if j.document_id],
        }
        db.commit()
        db.refresh(manifest)

    def list_jobs(self, workspace_id: str, db: Session, status_filter: Optional[str] = None) -> List[Dict[str, Any]]:
        q = db.query(IngestionJob).filter(IngestionJob.workspace_id == workspace_id)
        if status_filter:
            q = q.filter(IngestionJob.status == status_filter)
        rows = q.order_by(IngestionJob.created_at.desc()).limit(200).all()
        return [self._serialize_job(j) for j in rows]

    def list_manifests(self, workspace_id: str, db: Session) -> List[Dict[str, Any]]:
        rows = (
            db.query(IngestionManifest)
            .filter(IngestionManifest.workspace_id == workspace_id)
            .order_by(IngestionManifest.created_at.desc())
            .limit(100)
            .all()
        )
        return [self._serialize_manifest(m) for m in rows]

    @staticmethod
    def _serialize_job(j: IngestionJob) -> Dict[str, Any]:
        return {
            "id": j.id,
            "manifest_id": j.manifest_id,
            "filename": j.filename,
            "file_hash": j.file_hash,
            "status": j.status,
            "attempt_count": j.attempt_count,
            "max_attempts": j.max_attempts,
            "document_id": j.document_id,
            "dlp_findings_count": j.dlp_findings_count,
            "dlp_redacted_types": list(j.dlp_redacted_types or []),
            "error_message": j.error_message,
            "created_at": j.created_at.isoformat() if j.created_at else None,
            "finished_at": j.finished_at.isoformat() if j.finished_at else None,
        }

    @staticmethod
    def _serialize_manifest(m: IngestionManifest) -> Dict[str, Any]:
        return {
            "id": m.id,
            "run_type": m.run_type,
            "total_items": m.total_items,
            "succeeded_items": m.succeeded_items,
            "failed_items": m.failed_items,
            "dead_letter_items": m.dead_letter_items,
            "dlp_redactions": m.dlp_redactions,
            "manifest_json": m.manifest_json or {},
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }


ingestion_queue_service = IngestionQueueService()
