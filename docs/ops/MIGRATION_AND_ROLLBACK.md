# Schema Migration, Rollback & Credential Rotation Runbook

## 1. Pre-Migration Checklist (Staging & Production)
1. Confirm GitHub Actions CI (`secret-scan`, `backend`, `frontend`) is green on the release commit.
2. Run backup snapshot before applying schema changes:
   - **PostgreSQL / RDS:** `pg_dump -Fc "$DATABASE_URL" > eip_pre_deploy_$(date +%Y%m%d_%H%M%S).dump`
   - **Local / SQLite:** `python scripts/backup_restore_drill.py --source-url "$DATABASE_URL"`
3. Rotate legacy demo accounts / passwords **before** attaching any live internet host:
   - Set `DEMO_MODE_ENABLED=false` in production (or inject a newly generated `DEMO_ACCOUNT_PASSWORD` via Secrets Manager for staging only).
   - Deactivate or rotate passwords for any legacy seeded `engineer@enterprise.io` / `lead.architect@enterprise.io` accounts on existing RDS volumes.

## 2. Forward Upgrade
```bash
# Postgres with Alembic:
alembic -c backend/alembic.ini upgrade head
# Plus idempotent column checks in backend.app.db.session.init_db()
python -c "from backend.app.db.session import init_db; init_db()"
```

## 3. Rollback Procedure
1. **Application Rollback:** Re-point container tag or service revision to previous verified SHA (`e57e94a` / prior release) and restart Uvicorn workers.
2. **Schema Rollback (Postgres):**
   ```bash
   alembic -c backend/alembic.ini downgrade -1
   # If non-reversible data loss occurred, restore from pre-deploy pg_dump:
   pg_restore --clean --if-exists -d "$DATABASE_URL" eip_pre_deploy_<timestamp>.dump
   ```
3. **Post-Rollback Smoke:** Verify `GET /health` (`200`), `GET /ready` (`200`), pre-retrieval ACL test query, and audit log append.
