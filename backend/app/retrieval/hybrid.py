"""Hybrid Search Retriever combining dense, sparse BM25, RRF, query rewriting, filters, reranking, and freshness."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.embeddings.provider import get_embedding_provider
from backend.app.models.chunk import Chunk
from backend.app.models.document import Document
from backend.app.observability.langfuse_tracer import observe
from backend.app.repositories.vector_repo import vector_repo
from backend.app.retrieval.filters import RetrievalFilters, matches_filters
from backend.app.retrieval.query_rewriter import QueryPlan, rewrite_and_decompose
from backend.app.retrieval.reranker import RerankCandidate, get_reranker
from backend.app.security.acl import UserACLContext, acl_allows_document


@dataclass
class RetrievedChunk:
    """Standardized retrieval result with provenance, rerank scores, and version metadata."""
    chunk: Chunk
    score: float
    document_title: str
    rrf_score: float = 0.0
    rerank_score: float = 0.0
    freshness_boost: float = 0.0
    is_superseded: bool = False
    version: Optional[str] = None
    doc_metadata: Dict[str, Any] = field(default_factory=dict)
    reranker_provider: str = "none"


class HybridRetriever:
    """Executes filtered hybrid RRF retrieval with optional query rewriting, reranking, and freshness boost."""

    def __init__(self, rrf_k: int = settings.RRF_K):
        self.rrf_k = rrf_k

    def retrieve_with_trace(
        self,
        query: str,
        workspace_id: str,
        top_k: int = settings.TOP_K_RETRIEVAL,
        mode: str = "hybrid",
        db: Session = None,
        document_id: Optional[str] = None,
        filters: Optional[RetrievalFilters] = None,
        enable_reranker: bool = True,
        reranker_provider: Optional[str] = None,
        enable_query_rewrite: Optional[bool] = None,
        enable_freshness: Optional[bool] = None,
        user_acl: Optional[UserACLContext] = None,
    ) -> tuple[List[RetrievedChunk], Dict[str, Any]]:
        """Retrieve ranked chunks AND full query/filter/rerank trace with pre-retrieval ACL enforcement."""
        if not db:
            raise ValueError("Database session is required for retrieval")

        use_rewrite = getattr(settings, "ENABLE_QUERY_REWRITING", True) if enable_query_rewrite is None else enable_query_rewrite
        use_freshness = getattr(settings, "ENABLE_FRESHNESS_BOOST", True) if enable_freshness is None else enable_freshness

        all_docs = (
            db.query(Document)
            .filter(Document.workspace_id == workspace_id, Document.is_deleted == False)  # noqa: E712
            .all()
        )
        # Pre-retrieval ACL check BEFORE counting, filtering, dense/sparse search, or reranking
        acl_visible_docs = [d for d in all_docs if acl_allows_document(d, user_acl)]
        doc_map: Dict[str, Document] = {}
        allowed_doc_ids: set[str] = set()
        for d in acl_visible_docs:
            meta = d.doc_metadata or {}
            if matches_filters(meta, filters):
                doc_map[d.id] = d
                allowed_doc_ids.add(d.id)

        plan: QueryPlan = rewrite_and_decompose(query) if use_rewrite else QueryPlan(
            original_query=query, normalized_query=query, sub_queries=[query]
        )

        trace: Dict[str, Any] = {
            "query_plan": plan.to_trace_dict(),
            "filters": filters.to_dict() if filters else None,
            "allowed_docs_count": len(allowed_doc_ids),
            "total_docs_count": len(acl_visible_docs),
            "acl_enforced": True,
            "mode": mode,
            "reranker_enabled": enable_reranker,
        }

        if not allowed_doc_ids:
            trace["reranker_provider"] = "none"
            return [], trace

        # Filter document_id check
        if document_id and document_id not in allowed_doc_ids:
            trace["reranker_provider"] = "none"
            return [], trace

        allowed_id_list = list(allowed_doc_ids)
        candidate_k = max(top_k * 4, 20)
        rrf_scores: Dict[str, float] = {}
        chunk_map: Dict[str, Chunk] = {}

        if mode == "sparse":
            for sq in plan.sub_queries:
                for rank, (ch, _sc) in enumerate(
                    vector_repo.sparse_search(
                        sq, workspace_id, candidate_k, db, document_id, allowed_document_ids=allowed_id_list
                    ),
                    start=1,
                ):
                    if ch.document_id not in allowed_doc_ids:
                        continue
                    rrf_scores[ch.id] = rrf_scores.get(ch.id, 0.0) + (1.0 / (self.rrf_k + rank))
                    chunk_map[ch.id] = ch
        else:
            embedder = get_embedding_provider()
            for sq in plan.sub_queries:
                query_vector = embedder.embed_text(sq)
                if mode in ("dense", "hybrid"):
                    for rank, (ch, _sc) in enumerate(
                        vector_repo.similarity_search(
                            query_vector, workspace_id, candidate_k, db, document_id, allowed_document_ids=allowed_id_list
                        ),
                        start=1,
                    ):
                        if ch.document_id not in allowed_doc_ids:
                            continue
                        rrf_scores[ch.id] = rrf_scores.get(ch.id, 0.0) + (1.0 / (self.rrf_k + rank))
                        chunk_map[ch.id] = ch
                if mode == "hybrid":
                    for rank, (ch, _sc) in enumerate(
                        vector_repo.sparse_search(
                            sq, workspace_id, candidate_k, db, document_id, allowed_document_ids=allowed_id_list
                        ),
                        start=1,
                    ):
                        if ch.document_id not in allowed_doc_ids:
                            continue
                        rrf_scores[ch.id] = rrf_scores.get(ch.id, 0.0) + (1.0 / (self.rrf_k + rank))
                        chunk_map[ch.id] = ch

        # Build reranker candidates from top RRF hits
        sorted_ids = sorted(rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True)[:candidate_k]
        candidates = []
        for cid in sorted_ids:
            ch = chunk_map[cid]
            doc = doc_map.get(ch.document_id)
            meta = (doc.doc_metadata if doc else {}) or {}
            candidates.append(
                RerankCandidate(
                    chunk_id=cid,
                    content=ch.content,
                    document_title=doc.title if doc else "Unknown Document",
                    section_header=str((ch.chunk_metadata or {}).get("section_header") or ""),
                    rrf_score=round(rrf_scores[cid], 5),
                    doc_metadata=meta,
                )
            )

        reranker = get_reranker("none" if not enable_reranker else reranker_provider)
        reranked = reranker.rerank(query, candidates, enable_freshness=use_freshness)
        trace["reranker_provider"] = reranker.provider_name
        trace["candidate_count"] = len(candidates)

        results: List[RetrievedChunk] = []
        for item in reranked[:top_k]:
            ch = chunk_map[item.chunk_id]
            doc = doc_map.get(ch.document_id)
            meta = (doc.doc_metadata if doc else {}) or {}
            results.append(
                RetrievedChunk(
                    chunk=ch,
                    score=round(item.final_score, 5),
                    document_title=doc.title if doc else "Unknown Document",
                    rrf_score=item.rrf_score,
                    rerank_score=item.rerank_score,
                    freshness_boost=item.freshness_boost,
                    is_superseded=item.is_superseded,
                    version=str(meta.get("version")) if meta.get("version") is not None else None,
                    doc_metadata=meta,
                    reranker_provider=item.provider,
                )
            )
        return results, trace

    @observe(name="hybrid_retrieval")
    def retrieve(
        self,
        query: str,
        workspace_id: str,
        top_k: int = settings.TOP_K_RETRIEVAL,
        mode: str = "hybrid",
        db: Session = None,
        document_id: Optional[str] = None,
        filters: Optional[RetrievalFilters] = None,
        enable_reranker: bool = True,
        reranker_provider: Optional[str] = None,
        enable_query_rewrite: Optional[bool] = None,
        enable_freshness: Optional[bool] = None,
        user_acl: Optional[UserACLContext] = None,
    ) -> List[RetrievedChunk]:
        results, _trace = self.retrieve_with_trace(
            query=query,
            workspace_id=workspace_id,
            top_k=top_k,
            mode=mode,
            db=db,
            document_id=document_id,
            filters=filters,
            enable_reranker=enable_reranker,
            reranker_provider=reranker_provider,
            enable_query_rewrite=enable_query_rewrite,
            enable_freshness=enable_freshness,
            user_acl=user_acl,
        )
        return results


hybrid_retriever = HybridRetriever()
