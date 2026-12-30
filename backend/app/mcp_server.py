"""Zero-spend local MCP (Model Context Protocol) tool registry & JSON-RPC stdio dispatcher."""
from __future__ import annotations

import json
import sys
from typing import Any, Dict, List, Optional

from backend.app.db.session import SessionLocal, init_db
from backend.app.models.phase4 import WorkspaceAPIKey
from backend.app.models.user import User
from backend.app.security.acl import UserACLContext
from backend.app.services.rag_service import rag_service
from backend.app.services.signature_service import signature_service
from backend.app.services.visual_analytics_service import visual_analytics_service

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "search_knowledge_base",
        "description": "Pre-retrieval ACL-enforced hybrid search across engineering incident documents.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "top_k": {"type": "integer", "default": 5}},
            "required": ["query"],
        },
    },
    {
        "name": "ask_verified_rag",
        "description": "Ask EIP RAG with pinned Verified Answers, grounding checks, and ACL enforcement.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    },
    {
        "name": "get_service_risk_heatmap",
        "description": "Return ACL-filtered service x week incident risk matrix.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_war_room_brief",
        "description": "Assemble live-incident War Room timeline, likely causes, runbooks, and experts.",
        "inputSchema": {
            "type": "object",
            "properties": {"incident_query": {"type": "string"}, "service": {"type": "string"}},
            "required": ["incident_query"],
        },
    },
    {
        "name": "analyze_change_risk",
        "description": "Score a proposed PR/change diff against historical incidents and stale runbooks.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_title": {"type": "string"},
                "diff_text": {"type": "string"},
                "service": {"type": "string"},
            },
            "required": ["change_title"],
        },
    },
]


def _resolve_key_acl(api_key: str, db) -> tuple[WorkspaceAPIKey, UserACLContext]:
    import hashlib

    key_hash = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    key_row = (
        db.query(WorkspaceAPIKey)
        .filter(WorkspaceAPIKey.key_hash == key_hash, WorkspaceAPIKey.is_active == True)  # noqa: E712
        .first()
    )
    if not key_row:
        raise PermissionError("Invalid or inactive EIP workspace API key")
    owner = db.query(User).filter(User.id == key_row.user_id).first()
    groups = set(key_row.acl_groups or (owner.acl_groups if owner else []) or [])
    ctx = UserACLContext(
        user_id=key_row.user_id,
        email=owner.email if owner else key_row.name,
        role=owner.role if owner else "engineer",
        acl_groups={str(g).lower() for g in groups},
        allow_admin_bypass=False,
    )
    return key_row, ctx


def dispatch_mcp_request(payload: Dict[str, Any], *, api_key: str) -> Dict[str, Any]:
    """Execute one JSON-RPC 2.0 MCP call (initialize | tools/list | tools/call) with ACL enforcement."""
    req_id = payload.get("id")
    method = payload.get("method")
    params = payload.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"protocolVersion": "2024-11-05", "serverInfo": {"name": "eip-mcp", "version": "0.1.0"}},
        }
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments") or {}
        db = SessionLocal()
        try:
            key_row, ctx = _resolve_key_acl(api_key, db)
            ws_id = key_row.workspace_id
            if tool_name == "search_knowledge_base":
                out = rag_service.search(
                    query=args["query"],
                    workspace_id=ws_id,
                    top_k=int(args.get("top_k", 5)),
                    db=db,
                    user_acl=ctx,
                ).model_dump()
            elif tool_name == "ask_verified_rag":
                out = rag_service.generate_rag_response(
                    query=args["query"],
                    workspace_id=ws_id,
                    user_id=ctx.user_id,
                    db=db,
                    user_acl=ctx,
                ).model_dump()
            elif tool_name == "get_service_risk_heatmap":
                out = visual_analytics_service.service_risk_heatmap(workspace_id=ws_id, user_acl=ctx, db=db)
            elif tool_name == "get_war_room_brief":
                out = signature_service.war_room_brief(
                    workspace_id=ws_id,
                    incident_query=args["incident_query"],
                    service=args.get("service"),
                    user_acl=ctx,
                    db=db,
                )
            elif tool_name == "analyze_change_risk":
                out = signature_service.change_risk_radar(
                    workspace_id=ws_id,
                    change_title=args["change_title"],
                    diff_text=args.get("diff_text", ""),
                    touched_files=args.get("touched_files", []),
                    service=args.get("service"),
                    user_acl=ctx,
                    db=db,
                )
            else:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"}}

            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"content": [{"type": "text", "text": json.dumps(out, default=str)}]},
            }
        finally:
            db.close()

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unsupported method: {method}"}}


if __name__ == "__main__":
    import os

    init_db()
    api_key = os.getenv("EIP_API_KEY", "")
    for line in sys.stdin:
        if not line.strip():
            continue
        req = json.loads(line)
        print(json.dumps(dispatch_mcp_request(req, api_key=api_key)), flush=True)
