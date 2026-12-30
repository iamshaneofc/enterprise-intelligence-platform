# Security Hardening & Penetration-Test Self-Check Checklist

> **Audit Scope:** Local codebase & offline test suite (30 Dec 2026). External black-box pentest by an accredited firm is required prior to handling live customer production workloads.

## 1. Automated Dependency Audits
- **Frontend Production Audit (`npm audit --omit=dev`):** `0` critical, `1` high (`react-router` / `react-router-dom` advisory in `@6.28.0`; upgrade path is `@react-router-dom@7` or patched minor release). Dev-only tooling reported `12` total advisories across Vite/Vitest/Puppeteer.
- **Backend Dependency Audit (`pip-audit`):** `pip-audit` binary is not installed in the local offline environment; dependencies in `backend/requirements.txt` (`fastapi>=0.115.0`, `pyjwt>=2.8.0`, `bcrypt>=4.2.0`, `cryptography>=42.0.0`, `sqlalchemy>=2.0.30`) await CI/pip-audit verification when network vulnerability DB check is added.
- **Secret Scanning (`Gitleaks` + CI Regex Gate):** Clean (`0` leaks across tracked source and `frontend/dist/`).

## 2. Application Security Self-Checks
| Control | Status | Verification Evidence |
| :--- | :--- | :--- |
| **HTTP Security Headers** | Implemented | Middleware in `main.py` sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`. |
| **CORS Origin Restriction** | Implemented | `validate_production_security` & `main.py` reject `CORS_ORIGINS=["*"]` in `ENVIRONMENT=production`. |
| **JWT Signing & Expiry** | Implemented | HS256 signed tokens with mandatory `exp`, `iat`, `nbf`; weak default `SECRET_KEY` blocked in `production`. |
| **Auth & Public API Rate Limits** | Implemented | `RateLimitMiddleware` limits `/auth/*` (`10/60s`) & `/upload` (`5/300s`); `WorkspaceAPIKey` enforces per-key `rate_limit_per_min` HTTP `429` burst rejection. |
| **Pre-Retrieval Per-Doc ACLs** | Implemented | Restricted docs invisible across search, chat, citations, agents, visuals, Slack, Public API & MCP; `ALLOW_ADMIN_ACL_BYPASS=False` default. |
| **Cross-Tenant Workspace Isolation** | Implemented | `verify_workspace_access` & `verify_resource_workspace_match` reject foreign workspace IDs (`403`/`404`). |
| **Upload Limits & Malware Hook** | Implemented | 50 MB max size (`413`), strict extension + MIME allowlist (`415`), flagged `ENABLE_MALWARE_SCAN` EICAR/executable rejection (`422`). |
| **Prompt Injection & Untrusted Context** | Implemented | Promptfoo test suite (`test_security_suite.py`) + `<untrusted_document_context>` delimiters + action instruction stripping. |
| **Token Encryption at Rest (Connectors)** | Implemented | Fernet symmetric encryption (`connector.py` / `crypto.py`) with redacted previews only in API responses. |
