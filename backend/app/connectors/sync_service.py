"""Connector OAuth lifecycle, idempotent versioned sync, ACL mirroring, and deletion propagation."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.connectors.base import ExternalRecord
from backend.app.connectors.crypto import (
    create_signed_state,
    decrypt_credentials,
    encrypt_credentials,
    redact_secret,
    verify_signed_state,
)
from backend.app.connectors.providers import CONNECTOR_ORDER, get_connector
from backend.app.document_processing.chunker import document_chunker
from backend.app.document_processing.parsers import DocumentParser
from backend.app.document_processing.storage import storage_manager
from backend.app.embeddings.provider import get_embedding_provider
from backend.app.models.connector import ConnectorConnection, ConnectorSyncRun
from backend.app.models.document import Chunk, Document
from backend.app.models.user import User
from backend.app.services.audit_service import record_audit_event


class ConnectorSyncService:
    """Manages OAuth connection setup, incremental cursor syncs, upserts, ACL updates, and deletions."""

    def list_catalog_and_connections(self, workspace_id: str, db: Session) -> List[Dict[str, Any]]:
        conns = (
            db.query(ConnectorConnection)
            .filter(ConnectorConnection.workspace_id == workspace_id)
            .all()
        )
        by_provider = {c.provider: c for c in conns}
        rows: List[Dict[str, Any]] = []
        for idx, provider in enumerate(CONNECTOR_ORDER, start=1):
            adapter = get_connector(provider)
            c = by_provider.get(provider)
            token_preview = ""
            if c and c.encrypted_credentials:
                try:
                    creds = decrypt_credentials(c.encrypted_credentials)
                    token_preview = redact_secret(creds.get("access_token"))
                except Exception:
                    token_preview = "encrypted"
            rows.append(
                {
                    "order": idx,
                    "provider": provider,
                    "display_name": adapter.display_name,
                    "feature_flag": adapter.feature_flag_name,
                    "feature_enabled": adapter.is_feature_enabled(),
                    "mock_mode": adapter.is_mock_mode(),
                    "connection": (
                        {
                            "id": c.id,
                            "name": c.name,
                            "status": c.status,
                            "is_enabled": c.is_enabled,
                            "auth_mode": c.auth_mode,
                            "has_credentials": bool(c.encrypted_credentials),
                            "token_preview": token_preview,
                            "sync_cursor": c.sync_cursor,
                            "config_json": c.config_json or {},
                            "last_sync_at": c.last_sync_at.isoformat() if c.last_sync_at else None,
                            "last_error": c.last_error,
                        }
                        if c
                        else None
                    ),
                }
            )
        return rows

    def start_oauth(
        self,
        *,
        workspace_id: str,
        provider: str,
        user: User,
        config_json: Optional[Dict[str, Any]] = None,
        redirect_uri: Optional[str] = None,
        db: Session,
    ) -> Dict[str, Any]:
        adapter = get_connector(provider)
        adapter.ensure_enabled()

        conn = (
            db.query(ConnectorConnection)
            .filter(
                ConnectorConnection.workspace_id == workspace_id,
                ConnectorConnection.provider == adapter.provider,
            )
            .first()
        )
        if not conn:
            conn = ConnectorConnection(
                workspace_id=workspace_id,
                provider=adapter.provider,
                name=adapter.display_name,
                is_enabled=True,
                auth_mode="mock" if adapter.is_mock_mode() else "oauth2",
                config_json=config_json or {},
                status="disconnected",
                created_by=user.id,
            )
            db.add(conn)
            db.commit()
            db.refresh(conn)
        elif config_json:
            conn.config_json = {**(conn.config_json or {}), **config_json}
            db.commit()

        state = create_signed_state(
            {
                "purpose": "connector_oauth",
                "workspace_id": workspace_id,
                "provider": adapter.provider,
                "connection_id": conn.id,
                "user_id": user.id,
            }
        )
        authorize_url = adapter.build_authorize_url(workspace_id=workspace_id, state=state, redirect_uri=redirect_uri)
        return {
            "provider": adapter.provider,
            "connection_id": conn.id,
            "state": state,
            "authorize_url": authorize_url,
            "mock_mode": adapter.is_mock_mode(),
        }

    def complete_oauth(
        self,
        *,
        workspace_id: str,
        provider: str,
        code: str,
        state: str,
        user: User,
        db: Session,
    ) -> ConnectorConnection:
        adapter = get_connector(provider)
        adapter.ensure_enabled()
        claims = verify_signed_state(state, expected_purpose="connector_oauth")
        if claims.get("workspace_id") != workspace_id or claims.get("provider") != adapter.provider:
            raise ValueError("OAuth state workspace/provider mismatch")

        tokens = adapter.exchange_code(code)
        encrypted = encrypt_credentials(tokens)

        conn = (
            db.query(ConnectorConnection)
            .filter(
                ConnectorConnection.workspace_id == workspace_id,
                ConnectorConnection.provider == adapter.provider,
            )
            .first()
        )
        if not conn:
            conn = ConnectorConnection(
                workspace_id=workspace_id,
                provider=adapter.provider,
                name=adapter.display_name,
                is_enabled=True,
                auth_mode="mock" if adapter.is_mock_mode() else "oauth2",
                created_by=user.id,
            )
            db.add(conn)

        conn.encrypted_credentials = encrypted
        conn.status = "connected"
        conn.is_enabled = True
        conn.last_error = None
        db.commit()
        db.refresh(conn)

        record_audit_event(
            db,
            workspace_id=workspace_id,
            user_id=user.id,
            user_email=user.email,
            action="connector_oauth_connected",
            metadata={"provider": adapter.provider, "connection_id": conn.id, "mock_mode": adapter.is_mock_mode()},
        )
        return conn

    def run_sync(
        self,
        *,
        workspace_id: str,
        provider: str,
        user: User,
        db: Session,
        simulate_rate_limit: bool = False,
    ) -> ConnectorSyncRun:
        adapter = get_connector(provider)
        adapter.ensure_enabled()

        conn = (
            db.query(ConnectorConnection)
            .filter(
                ConnectorConnection.workspace_id == workspace_id,
                ConnectorConnection.provider == adapter.provider,
            )
            .first()
        )
        if not conn or not conn.encrypted_credentials:
            raise ValueError(f"Connector '{provider}' is not OAuth-connected in workspace {workspace_id}")

        creds = decrypt_credentials(conn.encrypted_credentials)
        cursor_before = conn.sync_cursor
        conn.status = "syncing"
        db.flush()

        run = ConnectorSyncRun(
            connection_id=conn.id,
            workspace_id=workspace_id,
            provider=adapter.provider,
            status="running",
            cursor_before=cursor_before,
        )
        db.add(run)
        db.commit()
        db.refresh(run)

        upserted = 0
        deleted = 0
        acl_updates = 0
        retries = 0
        try:
            batch, retries = adapter.sync_with_backoff(
                cursor=cursor_before,
                config=conn.config_json or {},
                credentials=creds,
                simulate_rate_limit=simulate_rate_limit,
            )
            for rec in batch.records:
                if rec.deleted:
                    if self._delete_record(conn, rec, db):
                        deleted += 1
                else:
                    did_upsert, did_acl = self._upsert_record(conn, rec, user, db)
                    if did_upsert:
                        upserted += 1
                    if did_acl:
                        acl_updates += 1

            conn.sync_cursor = batch.next_cursor or cursor_before
            conn.status = "connected"
            conn.last_sync_at = datetime.now(timezone.utc)
            conn.last_error = None

            run.status = "completed"
            run.cursor_after = conn.sync_cursor
            run.items_fetched = len(batch.records)
            run.items_upserted = upserted
            run.items_deleted = deleted
            run.acl_updates = acl_updates
            run.retries_attempted = retries
            run.finished_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(run)

            record_audit_event(
                db,
                workspace_id=workspace_id,
                user_id=user.id,
                user_email=user.email,
                action="connector_sync",
                metadata={
                    "provider": adapter.provider,
                    "sync_run_id": run.id,
                    "items_fetched": run.items_fetched,
                    "items_upserted": upserted,
                    "items_deleted": deleted,
                    "acl_updates": acl_updates,
                    "retries": retries,
                },
            )
            return run
        except Exception as exc:
            conn.status = "error"
            conn.last_error = str(exc)
            run.status = "failed"
            run.retries_attempted = retries
            run.error_message = str(exc)
            run.finished_at = datetime.now(timezone.utc)
            db.commit()
            db.refresh(run)
            raise

    def _delete_record(self, conn: ConnectorConnection, rec: ExternalRecord, db: Session) -> bool:
        existing = (
            db.query(Document)
            .filter(
                Document.workspace_id == conn.workspace_id,
                Document.connector_id == conn.id,
                Document.external_id == rec.external_id,
                Document.is_deleted == False,  # noqa: E712
            )
            .first()
        )
        if not existing:
            return False
        db.query(Chunk).filter(Chunk.document_id == existing.id).delete()
        existing.is_deleted = True
        existing.status = "deleted"
        existing.chunk_count = 0
        db.flush()
        return True

    def _upsert_record(
        self,
        conn: ConnectorConnection,
        rec: ExternalRecord,
        user: User,
        db: Session,
    ) -> tuple[bool, bool]:
        """Idempotent upsert by (connector_id, external_id, source_version) with ACL mirroring."""
        existing = (
            db.query(Document)
            .filter(
                Document.workspace_id == conn.workspace_id,
                Document.connector_id == conn.id,
                Document.external_id == rec.external_id,
            )
            .first()
        )

        norm_users = sorted({u.strip().lower() for u in (rec.acl_allowed_users or []) if u.strip()})
        norm_groups = sorted({g.strip().lower() for g in (rec.acl_allowed_groups or []) if g.strip()})
        acl_vis = "restricted" if (rec.acl_visibility == "restricted" or norm_users or norm_groups) else "workspace"

        if existing and not existing.is_deleted and existing.source_version == rec.source_version:
            acl_changed = (
                existing.acl_visibility != acl_vis
                or sorted(existing.acl_allowed_users or []) != norm_users
                or sorted(existing.acl_allowed_groups or []) != norm_groups
            )
            if acl_changed:
                existing.acl_visibility = acl_vis
                existing.acl_allowed_users = norm_users
                existing.acl_allowed_groups = norm_groups
                db.flush()
            return False, acl_changed

        content_bytes = (rec.content or "").encode("utf-8")
        file_path, file_hash, file_size = storage_manager.save_document(
            workspace_id=conn.workspace_id,
            filename=rec.filename,
            content=content_bytes,
        )
        _, ext = os.path.splitext(rec.filename.lower())
        file_type = ext.lstrip(".") or "md"

        blocks = DocumentParser.parse(file_path, file_type)
        chunks = document_chunker.chunk_blocks(blocks)
        embedder = get_embedding_provider()
        embeddings = embedder.embed_batch([c.content for c in chunks]) if chunks else []

        merged_meta = {
            **(rec.metadata or {}),
            "source": conn.provider,
            "external_id": rec.external_id,
            "source_version": rec.source_version,
            "external_url": rec.url,
            "effective_date": rec.updated_at[:10] if rec.updated_at else None,
            "acl_visibility": acl_vis,
        }

        if existing:
            db.query(Chunk).filter(Chunk.document_id == existing.id).delete()
            doc = existing
            doc.title = rec.title
            doc.filename = rec.filename
            doc.file_path = file_path
            doc.file_size_bytes = file_size
            doc.file_type = file_type
            doc.file_hash = file_hash
            doc.status = "completed"
            doc.chunk_count = len(chunks)
            doc.source_version = rec.source_version
            doc.acl_visibility = acl_vis
            doc.acl_allowed_users = norm_users
            doc.acl_allowed_groups = norm_groups
            doc.is_deleted = False
            doc.doc_metadata = merged_meta
        else:
            doc = Document(
                workspace_id=conn.workspace_id,
                title=rec.title,
                filename=rec.filename,
                file_path=file_path,
                file_size_bytes=file_size,
                file_type=file_type,
                file_hash=file_hash,
                status="completed",
                chunk_count=len(chunks),
                connector_id=conn.id,
                external_id=rec.external_id,
                source_version=rec.source_version,
                acl_visibility=acl_vis,
                acl_allowed_users=norm_users,
                acl_allowed_groups=norm_groups,
                is_deleted=False,
                created_by=user.id,
                doc_metadata=merged_meta,
            )
            db.add(doc)
        db.flush()

        for p_chunk, emb in zip(chunks, embeddings):
            db.add(
                Chunk(
                    document_id=doc.id,
                    workspace_id=conn.workspace_id,
                    chunk_index=p_chunk.chunk_index,
                    content=p_chunk.content,
                    chunk_metadata=p_chunk.metadata,
                    embedding=emb,
                )
            )
        db.flush()
        return True, True


connector_sync_service = ConnectorSyncService()
