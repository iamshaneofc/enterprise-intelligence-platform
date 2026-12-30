# Security Hardening & Penetration-Test Self-Check Checklist

> **Audit Scope:** Local codebase & offline test suite (30 Dec 2026). External black-box pentest by an accredited firm is required prior to handling live customer production workloads.

## 1. Automated Dependency Audits
- **Frontend Production Audit (`npm audit --omit=dev`):** **`0` vulnerabilities** (`0` critical, `0` high, `0` moderate, `0` low) after upgrading `react-router-dom` to `^7.18.8`.
- **Frontend Full Audit (`npm audit`, dev+prod):** `5` dev-only advisories remaining (all absent from built `frontend/dist/`):
  - Accepted dev-only (`vite@5.4.21` / `esbuild@<=0.24.2` moderate, `vitest@1.6.1` / `tinypool@<=2.1.1` critical, `vite-node@<=2.2.0-beta.2` moderate): remediation requires SemVer major jumps (`vite@8.4.6` + `vitest@5.1.2`); accepted as build/test-only local tooling never exposed in production bundles, queued for Vite/Vitest major upgrade sprint.
  - Resolved via `npm audit fix`: `cross-spawn` (critical), `parse5` (high), `ws` (high), `postcss-selector-parser` (moderate), `semver` (moderate).
- **Backend Dependency Audit (`pip-audit`):** `pip-audit` is integrated into GitHub Actions CI (`ci.yml`); not installed globally on local host.
- **Terraform IaC Validation (`terraform validate`):** Integrated into GitHub Actions CI (`terraform-validate` job running `terraform init -backend=false && terraform validate`, zero apply).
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
