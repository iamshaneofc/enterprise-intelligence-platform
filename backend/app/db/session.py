"""SQLAlchemy database engine and session management."""
from typing import Generator
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from sqlalchemy.engine import Engine

from backend.app.core.config import settings

connect_args = {}
engine_kwargs = {"pool_pre_ping": True, "echo": False}
if settings.DATABASE_URL.startswith("sqlite"):
    connect_args["check_same_thread"] = False
    if settings.DATABASE_URL not in ("sqlite://", "sqlite:///:memory:"):
        engine_kwargs["pool_size"] = 20
        engine_kwargs["max_overflow"] = 30

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    **engine_kwargs,
)

# Enable foreign keys and WAL concurrency pragmas in SQLite
if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db() -> Generator[Session, None, None]:
    """Dependency for yielding a scoped database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """Create all registered database tables and apply idempotent Phase 2 column upgrades."""
    import backend.app.models  # noqa: F401 - ensure all ORM models are registered on Base
    Base.metadata.create_all(bind=engine)
    _ensure_phase2_columns()


def _ensure_phase2_columns():
    """Idempotently add Phase 2 columns on pre-existing SQLite/Postgres databases."""
    inspector = inspect(engine)
    dialect = engine.dialect.name
    json_default = "'[]'" if dialect == "sqlite" else "'[]'::jsonb"
    alters = {
        "users": {
            "acl_groups": f"ALTER TABLE users ADD COLUMN acl_groups JSON NOT NULL DEFAULT {json_default}" if dialect == "sqlite" else "ALTER TABLE users ADD COLUMN acl_groups JSON NOT NULL DEFAULT '[]'",
            "external_idp_id": "ALTER TABLE users ADD COLUMN external_idp_id VARCHAR(255)",
            "auth_provider": "ALTER TABLE users ADD COLUMN auth_provider VARCHAR(50) NOT NULL DEFAULT 'local'",
        },
        "documents": {
            "connector_id": "ALTER TABLE documents ADD COLUMN connector_id VARCHAR(36)",
            "external_id": "ALTER TABLE documents ADD COLUMN external_id VARCHAR(255)",
            "source_version": "ALTER TABLE documents ADD COLUMN source_version VARCHAR(128)",
            "acl_visibility": "ALTER TABLE documents ADD COLUMN acl_visibility VARCHAR(32) NOT NULL DEFAULT 'workspace'",
            "acl_allowed_users": "ALTER TABLE documents ADD COLUMN acl_allowed_users JSON NOT NULL DEFAULT '[]'",
            "acl_allowed_groups": "ALTER TABLE documents ADD COLUMN acl_allowed_groups JSON NOT NULL DEFAULT '[]'",
            "is_deleted": "ALTER TABLE documents ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT 0" if dialect == "sqlite" else "ALTER TABLE documents ADD COLUMN is_deleted BOOLEAN NOT NULL DEFAULT FALSE",
        },
        "workspaces": {
            "retention_days": "ALTER TABLE workspaces ADD COLUMN retention_days INTEGER NOT NULL DEFAULT 365",
            "data_residency": "ALTER TABLE workspaces ADD COLUMN data_residency VARCHAR(64) NOT NULL DEFAULT 'us-east-local'",
            "freshness_sla_days": "ALTER TABLE workspaces ADD COLUMN freshness_sla_days INTEGER NOT NULL DEFAULT 90",
            "dlp_enabled": "ALTER TABLE workspaces ADD COLUMN dlp_enabled BOOLEAN NOT NULL DEFAULT 1" if dialect == "sqlite" else "ALTER TABLE workspaces ADD COLUMN dlp_enabled BOOLEAN NOT NULL DEFAULT TRUE",
        },
    }
    with engine.begin() as conn:
        for table, cols in alters.items():
            if not inspector.has_table(table):
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for col_name, ddl in cols.items():
                if col_name not in existing:
                    conn.execute(text(ddl))

