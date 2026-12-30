"""Chat, Search, and Citation schemas."""
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, ConfigDict


class CitationResponse(BaseModel):
    marker: str  # e.g., [c_0], [c_1]
    document_id: str
    document_title: str
    chunk_id: str
    snippet: str
    score: float
    version: Optional[str] = None
    effective_date: Optional[str] = None
    is_superseded: bool = False
    rerank_score: Optional[float] = None


class SearchResultItem(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    content: str
    score: float
    chunk_index: int
    metadata: Dict[str, Any] = Field(default_factory=dict)
    rrf_score: Optional[float] = None
    rerank_score: Optional[float] = None
    freshness_boost: Optional[float] = None
    is_superseded: bool = False
    version: Optional[str] = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    workspace_id: str
    top_k: int = Field(default=5, ge=1, le=50)
    mode: str = Field(default="hybrid", pattern="^(hybrid|dense|sparse)$")
    source: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    service: Optional[str] = None
    severity: Optional[str] = None
    owner: Optional[str] = None
    doc_type: Optional[str] = None
    include_superseded: bool = True
    enable_reranker: bool = True
    enable_query_rewrite: bool = True


class SearchResponse(BaseModel):
    query: str
    mode: str
    results: List[SearchResultItem]
    total_results: int
    trace: Optional[Dict[str, Any]] = None


class ChatRequest(BaseModel):
    query: str = Field(min_length=1)
    workspace_id: str
    conversation_id: Optional[str] = None
    top_k: int = Field(default=5, ge=1, le=20)
    source: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    service: Optional[str] = None
    severity: Optional[str] = None
    owner: Optional[str] = None
    doc_type: Optional[str] = None
    include_superseded: bool = True
    enable_reranker: bool = True
    enable_query_rewrite: bool = True


class ChatResponse(BaseModel):
    answer: str
    conversation_id: str
    message_id: str
    citations: List[CitationResponse] = Field(default_factory=list)
    is_abstention: bool = False
    ungrounded_claims: List[str] = Field(default_factory=list)
    model_used: str
    provider_used: str
    latency_ms: int
    trace: Optional[Dict[str, Any]] = None
    verified_answer: Optional[Dict[str, Any]] = None


class MessageResponse(BaseModel):
    id: str
    role: str
    content: str
    citations: List[CitationResponse] = Field(default_factory=list)
    trace: Optional[Dict[str, Any]] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ConversationResponse(BaseModel):
    id: str
    workspace_id: str
    title: str
    summary: Optional[str] = None
    messages: List[MessageResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
