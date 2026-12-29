"""Provider-abstracted cross-encoder reranker & freshness/version-aware scoring.

Supports:
    - local_lexical (default, zero-spend deterministic cross-term + bigram + heading scorer)
    - cross_encoder (optional local/free sentence-transformers CrossEncoder when installed)
    - none          (pass-through for A/B baseline evaluation)
"""
from __future__ import annotations

import math
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from backend.app.core.config import settings
from backend.app.core.logging import logger

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_\-]{2,}")


def _tokens(text: str) -> List[str]:
    return _TOKEN_RE.findall((text or "").lower())


def compute_freshness_adjustment(
    doc_metadata: Optional[Dict[str, Any]],
    *,
    now_utc: Optional[datetime] = None,
) -> Tuple[float, bool]:
    """Return (score_adjustment, is_superseded) based on version & effective_date."""
    meta = doc_metadata or {}
    is_superseded = bool(meta.get("is_superseded", False))
    adj = 0.0

    # Explicit superseded penalty ensures newer canonical versions outrank stale copies
    if is_superseded:
        adj -= 0.18

    # Version bump bonus (capped)
    raw_ver = meta.get("version")
    if raw_ver is not None:
        try:
            ver_num = float(str(raw_ver).lstrip("vV"))
            adj += min(max(ver_num - 1.0, 0.0) * 0.03, 0.09)
        except ValueError:
            pass

    # Recency boost decaying smoothly over 365 days
    eff = meta.get("effective_date") or meta.get("incident_date")
    if eff:
        try:
            dt = datetime.fromisoformat(str(eff).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            now = now_utc or datetime.now(timezone.utc)
            age_days = max((now - dt).days, 0)
            adj += 0.06 * math.exp(-age_days / 365.0)
        except ValueError:
            pass

    return round(adj, 5), is_superseded


@dataclass
class RerankCandidate:
    chunk_id: str
    content: str
    document_title: str
    section_header: str
    rrf_score: float
    doc_metadata: Dict[str, Any]


@dataclass
class RerankScored:
    chunk_id: str
    rrf_score: float
    rerank_score: float
    freshness_boost: float
    is_superseded: bool
    final_score: float
    provider: str


class BaseReranker(ABC):
    provider_name: str = "base"

    @abstractmethod
    def rerank(
        self,
        query: str,
        candidates: List[RerankCandidate],
        *,
        enable_freshness: bool = True,
    ) -> List[RerankScored]:
        ...


class NoOpReranker(BaseReranker):
    provider_name = "none"

    def rerank(
        self,
        query: str,
        candidates: List[RerankCandidate],
        *,
        enable_freshness: bool = True,
    ) -> List[RerankScored]:
        out: List[RerankScored] = []
        for c in candidates:
            boost, sup = compute_freshness_adjustment(c.doc_metadata) if enable_freshness else (0.0, bool(c.doc_metadata.get("is_superseded", False)))
            out.append(
                RerankScored(
                    chunk_id=c.chunk_id,
                    rrf_score=c.rrf_score,
                    rerank_score=c.rrf_score,
                    freshness_boost=boost,
                    is_superseded=sup,
                    final_score=round(c.rrf_score + (boost * 0.05), 5),
                    provider=self.provider_name,
                )
            )
        out.sort(key=lambda x: x.final_score, reverse=True)
        return out


class LocalLexicalReranker(BaseReranker):
    """Zero-spend deterministic cross-term reranker combining coverage, bigrams, and title/header match."""

    provider_name = "local_lexical"

    def rerank(
        self,
        query: str,
        candidates: List[RerankCandidate],
        *,
        enable_freshness: bool = True,
    ) -> List[RerankScored]:
        q_toks = _tokens(query)
        q_set = set(q_toks)
        q_bigrams = set(zip(q_toks, q_toks[1:])) if len(q_toks) > 1 else set()
        q_lower = (query or "").lower().strip()

        scored: List[RerankScored] = []
        for c in candidates:
            body_toks = _tokens(c.content)
            body_set = set(body_toks)
            title_set = set(_tokens(f"{c.document_title} {c.section_header}"))
            body_bigrams = set(zip(body_toks, body_toks[1:])) if len(body_toks) > 1 else set()

            coverage = len(q_set & body_set) / max(len(q_set), 1)
            title_cov = len(q_set & title_set) / max(len(q_set), 1)
            bigram_cov = len(q_bigrams & body_bigrams) / max(len(q_bigrams), 1) if q_bigrams else 0.0
            exact_phrase = 0.12 if (len(q_lower) >= 8 and q_lower in (c.content or "").lower()) else 0.0
            is_heading_stub = len(body_toks) < 12

            # Weighted cross-signal score normalized roughly to [0, 1]
            # Prevent ultra-short title-only heading chunks from beating full factual body chunks
            raw_rerank = min(0.60 * coverage + 0.20 * title_cov + 0.20 * bigram_cov + exact_phrase, 1.0)
            if is_heading_stub:
                raw_rerank *= 0.65
            rerank_score = round(raw_rerank, 5)
            boost, sup = (
                compute_freshness_adjustment(c.doc_metadata)
                if enable_freshness
                else (0.0, bool(c.doc_metadata.get("is_superseded", False)))
            )
            # Blend RRF + rerank + freshness cleanly
            final = round(0.45 * min(c.rrf_score * 30.0, 1.0) + 0.55 * rerank_score + boost, 5)
            scored.append(
                RerankScored(
                    chunk_id=c.chunk_id,
                    rrf_score=c.rrf_score,
                    rerank_score=rerank_score,
                    freshness_boost=boost,
                    is_superseded=sup,
                    final_score=final,
                    provider=self.provider_name,
                )
            )
        scored.sort(key=lambda x: x.final_score, reverse=True)
        return scored


class CrossEncoderReranker(BaseReranker):
    """Optional local/free HuggingFace sentence-transformers CrossEncoder reranker."""

    provider_name = "cross_encoder"

    def __init__(self, model_name: Optional[str] = None):
        self.model_name = model_name or getattr(settings, "RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
        self._model = None
        self._fallback = LocalLexicalReranker()

    def _load(self):
        if self._model is not None:
            return self._model
        try:
            from sentence_transformers import CrossEncoder  # type: ignore

            self._model = CrossEncoder(self.model_name)
            return self._model
        except Exception as exc:
            logger.warning(f"CrossEncoder unavailable ({exc}); falling back to LocalLexicalReranker")
            return None

    def rerank(
        self,
        query: str,
        candidates: List[RerankCandidate],
        *,
        enable_freshness: bool = True,
    ) -> List[RerankScored]:
        model = self._load()
        if model is None or not candidates:
            return self._fallback.rerank(query, candidates, enable_freshness=enable_freshness)
        pairs = [(query, f"{c.document_title}\n{c.section_header}\n{c.content}") for c in candidates]
        raw_scores = model.predict(pairs)
        scored: List[RerankScored] = []
        for c, raw in zip(candidates, raw_scores):
            norm = 1.0 / (1.0 + math.exp(-float(raw)))
            boost, sup = (
                compute_freshness_adjustment(c.doc_metadata)
                if enable_freshness
                else (0.0, bool(c.doc_metadata.get("is_superseded", False)))
            )
            scored.append(
                RerankScored(
                    chunk_id=c.chunk_id,
                    rrf_score=c.rrf_score,
                    rerank_score=round(norm, 5),
                    freshness_boost=boost,
                    is_superseded=sup,
                    final_score=round(0.25 * min(c.rrf_score * 30.0, 1.0) + 0.75 * norm + boost, 5),
                    provider=self.provider_name,
                )
            )
        scored.sort(key=lambda x: x.final_score, reverse=True)
        return scored


def get_reranker(provider_name: Optional[str] = None) -> BaseReranker:
    name = (provider_name or getattr(settings, "RERANKER_PROVIDER", "local_lexical") or "local_lexical").strip().lower()
    if name == "none":
        return NoOpReranker()
    if name == "cross_encoder":
        return CrossEncoderReranker()
    return LocalLexicalReranker()
