"""Local Backup & Restore Verification Drill into a Fresh Isolated Database.

Seeds or reads a source database, exports logical table snapshots (JSONL) + manifest,
restores into a brand-new SQLite database, and asserts exact row-count parity.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Type

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Ensure repo root is importable
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("USE_FAKE_LLM", "true")
os.environ.setdefault("USE_FAKE_EMBEDDINGS", "true")

from backend.app.db.session import Base
import backend.app.models  # noqa: F401 - register all ORM models


def _table_order() -> List[str]:
    return [t.name for t in Base.metadata.sorted_tables]


def _seed_sample_source(source_url: str) -> None:
    from backend.app.models.user import User
    from backend.app.models.workspace import Workspace, WorkspaceMember
    from backend.app.models.document import Document, Chunk
    from backend.app.models.audit import AuditLog
    from backend.app.models.phase4 import ActionItem, VerifiedAnswer

    eng = create_engine(source_url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    Sess = sessionmaker(bind=eng)
    db = Sess()
    try:
        u = User(
            id=str(uuid.uuid4()),
            email="drill.admin@acme.io",
            hashed_password="bcrypt-placeholder-hash",
            full_name="Drill Admin",
            role="admin",
            is_active=True,
            acl_groups=["sre-oncall"],
        )
        db.add(u)
        db.flush()
        ws = Workspace(
            id=str(uuid.uuid4()),
            name="Backup Drill Workspace",
            slug="backup-drill-ws",
            owner_id=u.id,
            retention_days=365,
            data_residency="us-east-local",
            freshness_sla_days=90,
            dlp_enabled=True,
        )
        db.add(ws)
        db.flush()
        db.add(WorkspaceMember(workspace_id=ws.id, user_id=u.id, role="admin"))
        doc = Document(
            id=str(uuid.uuid4()),
            workspace_id=ws.id,
            title="Drill Postmortem",
            filename="drill_postmortem.md",
            file_path="storage/documents/drill_postmortem.md",
            file_size_bytes=128,
            file_type="md",
            file_hash="a" * 64,
            status="completed",
            chunk_count=1,
            doc_metadata={"service": "payments-api", "owner": "drill.admin@acme.io"},
            created_by=u.id,
        )
        db.add(doc)
        db.flush()
        db.add(
            Chunk(
                id=str(uuid.uuid4()),
                document_id=doc.id,
                workspace_id=ws.id,
                chunk_index=0,
                content="Drill verified passage: connection pool limit recovered to 200.",
                chunk_metadata={"section_header": "Resolution"},
                embedding=[0.01] * 1536,
            )
        )
        db.add(
            ActionItem(
                workspace_id=ws.id,
                document_id=doc.id,
                service="payments-api",
                title="Verify automated backup drill weekly",
                owner="drill.admin@acme.io",
                due_date="2027-01-15",
                status="open",
            )
        )
        db.add(
            VerifiedAnswer(
                workspace_id=ws.id,
                question_pattern="What is the pool limit?",
                normalized_question="what is the pool limit",
                answer_text="200 connections",
                citations_json=[{"document_id": doc.id, "document_title": doc.title}],
                approved_by=u.email,
            )
        )
        db.add(
            AuditLog(
                workspace_id=ws.id,
                user_id=u.id,
                user_email=u.email,
                action="backup_drill_seed",
                accessed_document_ids=[doc.id],
            )
        )
        db.commit()
    finally:
        db.close()
        eng.dispose()


def run_drill(source_url: str | None = None) -> Dict[str, object]:
    tmp_dir = Path(tempfile.mkdtemp(prefix="eip_backup_drill_"))
    try:
        if not source_url:
            src_db = tmp_dir / "source_drill.db"
            source_url = f"sqlite:///{src_db.as_posix()}"
            _seed_sample_source(source_url)

        src_engine = create_engine(
            source_url,
            connect_args={"check_same_thread": False} if source_url.startswith("sqlite") else {},
        )
        dump_dir = tmp_dir / "snapshot"
        dump_dir.mkdir(parents=True, exist_ok=True)

        source_counts: Dict[str, int] = {}
        table_names = _table_order()

        with src_engine.connect() as conn:
            for tname in table_names:
                table = Base.metadata.tables[tname]
                rows = conn.execute(table.select()).mappings().all()
                source_counts[tname] = len(rows)
                out_file = dump_dir / f"{tname}.jsonl"
                with out_file.open("w", encoding="utf-8") as fh:
                    for r in rows:
                        serializable = {}
                        for k, v in dict(r).items():
                            if isinstance(v, datetime):
                                serializable[k] = {"__dt__": v.isoformat()}
                            else:
                                serializable[k] = v
                        fh.write(json.dumps(serializable) + "\n")

        manifest = {
            "created_at": datetime.now(timezone.utc).isoformat(),
            "tables": source_counts,
        }
        (dump_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        # Restore into a brand-new clean SQLite DB
        restored_db = tmp_dir / "restored_fresh.db"
        restored_url = f"sqlite:///{restored_db.as_posix()}"
        dst_engine = create_engine(restored_url, connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=dst_engine)

        restored_counts: Dict[str, int] = {}
        with dst_engine.begin() as conn:
            for tname in table_names:
                table = Base.metadata.tables[tname]
                in_file = dump_dir / f"{tname}.jsonl"
                batch = []
                for line in in_file.read_text(encoding="utf-8").splitlines():
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    for k, v in list(row.items()):
                        if isinstance(v, dict) and "__dt__" in v:
                            row[k] = datetime.fromisoformat(v["__dt__"])
                    batch.append(row)
                if batch:
                    conn.execute(table.insert(), batch)

        with dst_engine.connect() as conn:
            for tname in table_names:
                cnt = conn.execute(text(f'SELECT COUNT(*) FROM "{tname}"')).scalar_one()
                restored_counts[tname] = int(cnt)

        mismatches = {
            t: (source_counts[t], restored_counts[t])
            for t in table_names
            if source_counts[t] != restored_counts[t]
        }
        src_engine.dispose()
        dst_engine.dispose()

        if mismatches:
            raise AssertionError(f"Backup restore count mismatches: {mismatches}")

        return {
            "drill_status": "PASS",
            "tables_verified": len(table_names),
            "non_empty_tables": {k: v for k, v in restored_counts.items() if v > 0},
            "total_rows_restored": sum(restored_counts.values()),
        }
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-url", default=None)
    args = parser.parse_args()
    result = run_drill(source_url=args.source_url)
    print(json.dumps(result, indent=2))
