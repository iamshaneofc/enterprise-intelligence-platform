"""Conversational session management endpoints."""
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from backend.app.db.session import get_db
from backend.app.models.user import User
from backend.app.models.document import Document
from backend.app.models.conversation import Conversation, Message, Citation
from backend.app.api.dependencies import get_current_user, verify_workspace_access
from backend.app.schemas.chat import ConversationResponse, MessageResponse, CitationResponse
from backend.app.security.acl import UserACLContext, acl_allows_document, build_acl_context

router = APIRouter(prefix="/workspaces/{workspace_id}/conversations", tags=["Conversations"])


def _build_conversation_response(
    conv: Conversation,
    db: Session = None,
    user_acl: Optional[UserACLContext] = None,
) -> ConversationResponse:
    """Build a ConversationResponse, redacting citations whose source ACL was later revoked."""
    doc_lookup = {}
    if db is not None:
        doc_ids = {c.document_id for msg in conv.messages for c in msg.citations}
        if doc_ids:
            for d in db.query(Document).filter(Document.id.in_(doc_ids)).all():
                doc_lookup[d.id] = d

    messages_out = []
    for msg in conv.messages:
        cits = []
        for c in msg.citations:
            doc = doc_lookup.get(c.document_id)
            if doc is not None and not acl_allows_document(doc, user_acl):
                cits.append(
                    CitationResponse(
                        marker=c.citation_marker,
                        document_id=c.document_id,
                        document_title="[Access Revoked]",
                        chunk_id=c.chunk_id,
                        snippet="[Source excerpt withheld by document ACL]",
                        score=0.0,
                        is_superseded=False,
                    )
                )
                continue
            meta = (doc.doc_metadata if doc else {}) or {}
            is_sup = bool(meta.get("is_superseded", False))
            base_title = doc.title if doc else "Indexed Source"
            title = f"{base_title} [Superseded]" if is_sup and "[Superseded]" not in base_title else base_title
            cits.append(
                CitationResponse(
                    marker=c.citation_marker,
                    document_id=c.document_id,
                    document_title=title,
                    chunk_id=c.chunk_id,
                    snippet=c.snippet,
                    score=c.score,
                    version=str(meta.get("version")) if meta.get("version") is not None else None,
                    effective_date=str(meta.get("effective_date") or meta.get("incident_date")) if (meta.get("effective_date") or meta.get("incident_date")) else None,
                    is_superseded=is_sup,
                )
            )
        msg_meta = msg.msg_metadata or {}
        messages_out.append(
            MessageResponse(
                id=msg.id,
                role=msg.role,
                content=msg.content,
                citations=cits,
                trace=msg_meta.get("retrieval_trace"),
                created_at=msg.created_at,
            )
        )

    return ConversationResponse(
        id=conv.id,
        workspace_id=conv.workspace_id,
        title=conv.title,
        summary=conv.summary,
        messages=messages_out,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


@router.get("", response_model=List[ConversationResponse])
def list_conversations(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all active conversations in workspace."""
    verify_workspace_access(workspace_id, current_user, db)
    conversations = db.query(Conversation).options(
        joinedload(Conversation.messages).joinedload(Message.citations)
    ).filter(
        Conversation.workspace_id == workspace_id,
        Conversation.user_id == current_user.id,
    ).order_by(Conversation.updated_at.desc()).all()
    
    user_acl = build_acl_context(current_user)
    return [_build_conversation_response(conv, db=db, user_acl=user_acl) for conv in conversations]


@router.get("/{conversation_id}", response_model=ConversationResponse)
def get_conversation(
    workspace_id: str,
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve full conversation details with message history and citations."""
    verify_workspace_access(workspace_id, current_user, db)
    conv = db.query(Conversation).options(
        joinedload(Conversation.messages).joinedload(Message.citations)
    ).filter(
        Conversation.id == conversation_id,
        Conversation.workspace_id == workspace_id,
        Conversation.user_id == current_user.id,
    ).first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    return _build_conversation_response(conv, db=db, user_acl=build_acl_context(current_user))


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    workspace_id: str,
    conversation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Delete a conversation and its messages."""
    verify_workspace_access(workspace_id, current_user, db)
    conv = db.query(Conversation).filter(
        Conversation.id == conversation_id,
        Conversation.workspace_id == workspace_id,
        Conversation.user_id == current_user.id,
    ).first()
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    
    db.delete(conv)
    db.commit()
    return None

