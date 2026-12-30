"""Vector and Hybrid Search Repository with dual PostgreSQL pgvector and cached SQLite NumPy/BM25 support."""
from __future__ import annotations

import json
import math
import re
import threading
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import numpy as np
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from backend.app.core.logging import logger
from backend.app.models.chunk import Chunk

_LEXICAL_STOPWORDS: Set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
    "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down",
    "during", "each", "few", "for", "from", "further", "had", "hadn't", "has",
    "hasn't", "have", "haven't", "having", "he", "her", "here", "hers", "him",
    "his", "how", "i", "if", "in", "into", "is", "isn't", "it", "its", "just",
    "me", "more", "most", "my", "myself", "no", "nor", "not", "of", "off", "on",
    "once", "only", "or", "other", "our", "ours", "out", "over", "own", "same",
    "should", "so", "some", "such", "than", "that", "the", "their", "theirs", "them",
    "then", "there", "these", "they", "this", "those", "through", "to", "too",
    "under", "until", "up", "very", "was", "wasn't", "we", "were", "what", "when",
    "where", "which", "while", "who", "whom", "why", "will", "with", "would",
    "you", "your", "yours", "tell", "give", "please", "know", "show", "find",
}

_TOKEN_RE = re.compile(r"\b[a-zA-Z0-9_\-]{2,}\b")


def _tokenize_text(text: str) -> List[str]:
    """Extract alphanumeric, underscore, and hyphen tokens normalized to lower case."""
    if not text:
        return []
    return _TOKEN_RE.findall(text.lower())


@dataclass
class _CachedChunkRecord:
    id: str
    document_id: str
    workspace_id: str
    chunk_index: int
    content: str
    chunk_metadata: Dict[str, Any]
    created_at: Any
    raw_embedding: Optional[List[float]]

    def to_chunk(self) -> Chunk:
        return Chunk(
            id=self.id,
            document_id=self.document_id,
            workspace_id=self.workspace_id,
            chunk_index=self.chunk_index,
            content=self.content,
            chunk_metadata=self.chunk_metadata,
            embedding=self.raw_embedding,
            created_at=self.created_at,
        )


@dataclass
class _WorkspaceIndex:
    signature: Tuple[int, Optional[str], Optional[str]]
    records: List[_CachedChunkRecord]
    doc_ids: List[str]
    # Dense NumPy matrix aligned by index (N x D) with zero-norm rows having 0 vector
    norm_matrix: Optional[np.ndarray]
    valid_vec_mask: Optional[np.ndarray]
    # Pre-tokenized BM25 inverted index: term -> list of (record_idx, tf)
    postings: Dict[str, List[Tuple[int, int]]]
    doc_lens: np.ndarray
    avg_doc_len: float


class VectorRepository:
    """Repository handling dense vector similarity and sparse lexical search over document chunks."""

    def __init__(self) -> None:
        self._cache_lock = threading.Lock()
        self._build_locks: Dict[Tuple[str, str], threading.Lock] = {}
        self._workspace_cache: Dict[Tuple[str, str], _WorkspaceIndex] = {}

    def invalidate_workspace_cache(self, workspace_id: Optional[str] = None) -> None:
        with self._cache_lock:
            if workspace_id is None:
                self._workspace_cache.clear()
            else:
                for key in [k for k in self._workspace_cache if k[1] == workspace_id]:
                    self._workspace_cache.pop(key, None)

    @staticmethod
    def cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
        """Compute cosine similarity between two float vectors."""
        if not vec_a or not vec_b or len(vec_a) != len(vec_b):
            return 0.0
        a = np.array(vec_a, dtype=np.float32)
        b = np.array(vec_b, dtype=np.float32)
        norm_a = np.linalg.norm(a)
        norm_b = np.linalg.norm(b)
        if norm_a == 0.0 or norm_b == 0.0:
            return 0.0
        return float(np.dot(a, b) / (norm_a * norm_b))

    def _get_workspace_index(self, workspace_id: str, db: Session) -> Optional[_WorkspaceIndex]:
        """Return validated cached matrix + BM25 index for workspace, skipping cache on dirty session."""
        if db.new or db.dirty or db.deleted:
            return None

        db_key = str(db.bind.url) if db.bind else "default"
        sig_row = (
            db.query(
                func.count(Chunk.id),
                func.max(Chunk.created_at),
                func.max(Chunk.id),
            )
            .filter(Chunk.workspace_id == workspace_id)
            .first()
        )
        cnt = int(sig_row[0] or 0) if sig_row else 0
        max_dt = str(sig_row[1]) if sig_row and sig_row[1] is not None else None
        max_id = str(sig_row[2]) if sig_row and sig_row[2] is not None else None
        sig = (cnt, max_dt, max_id)
        cache_key = (db_key, workspace_id)

        with self._cache_lock:
            existing = self._workspace_cache.get(cache_key)
            if existing is not None and existing.signature == sig:
                return existing
            build_lock = self._build_locks.setdefault(cache_key, threading.Lock())

        with build_lock:
            with self._cache_lock:
                existing = self._workspace_cache.get(cache_key)
                if existing is not None and existing.signature == sig:
                    return existing

            # Query lightweight scalar tuples; parse embedding JSON only once per chunk
        # Note indentation matches inside `with build_lock:`
            rows = (
                db.query(
                    Chunk.id,
                    Chunk.document_id,
                    Chunk.workspace_id,
                    Chunk.chunk_index,
                    Chunk.content,
                    Chunk.chunk_metadata,
                    Chunk.embedding,
                    Chunk.created_at,
                )
                .filter(Chunk.workspace_id == workspace_id)
                .all()
            )

            records: List[_CachedChunkRecord] = []
            doc_ids: List[str] = []
            raw_vecs: List[Optional[np.ndarray]] = []
            postings: Dict[str, List[Tuple[int, int]]] = {}
            doc_lens_list: List[int] = []
            emb_dim = 0

            for idx, r in enumerate(rows):
                emb_val = r[6]
                parsed_vec: Optional[List[float]] = None
                np_vec: Optional[np.ndarray] = None
                if isinstance(emb_val, str):
                    try:
                        loaded = json.loads(emb_val)
                        if isinstance(loaded, list) and loaded:
                            parsed_vec = [float(x) for x in loaded]
                    except Exception:
                        parsed_vec = None
                elif isinstance(emb_val, (list, tuple)) and emb_val:
                    parsed_vec = [float(x) for x in emb_val]

                if parsed_vec:
                    arr = np.asarray(parsed_vec, dtype=np.float32)
                    norm = float(np.linalg.norm(arr))
                    if norm > 0.0:
                        np_vec = arr / norm
                        emb_dim = len(arr)

                rec = _CachedChunkRecord(
                    id=r[0],
                    document_id=r[1],
                    workspace_id=r[2],
                    chunk_index=int(r[3] or 0),
                    content=r[4] or "",
                    chunk_metadata=r[5] if isinstance(r[5], dict) else {},
                    created_at=r[7],
                    raw_embedding=parsed_vec,
                )
                records.append(rec)
                doc_ids.append(r[1])
                raw_vecs.append(np_vec)

                tokens = _tokenize_text(rec.content)
                doc_lens_list.append(len(tokens))
                if tokens:
                    tf_map: Dict[str, int] = {}
                    for tok in tokens:
                        tf_map[tok] = tf_map.get(tok, 0) + 1
                    for tok, tf in tf_map.items():
                        postings.setdefault(tok, []).append((idx, tf))

            n = len(records)
            norm_matrix: Optional[np.ndarray] = None
            valid_vec_mask: Optional[np.ndarray] = None
            if n > 0 and emb_dim > 0:
                norm_matrix = np.zeros((n, emb_dim), dtype=np.float32)
                valid_vec_mask = np.zeros(n, dtype=bool)
                for idx, vec in enumerate(raw_vecs):
                    if vec is not None and len(vec) == emb_dim:
                        norm_matrix[idx] = vec
                        valid_vec_mask[idx] = True

            doc_lens_arr = np.asarray(doc_lens_list, dtype=np.float32)
            avg_doc_len = float(doc_lens_arr.mean()) if n > 0 else 1.0

            built = _WorkspaceIndex(
                signature=sig,
                records=records,
                doc_ids=doc_ids,
                norm_matrix=norm_matrix,
                valid_vec_mask=valid_vec_mask,
                postings=postings,
                doc_lens=doc_lens_arr,
                avg_doc_len=max(avg_doc_len, 1.0),
            )
            with self._cache_lock:
                self._workspace_cache[cache_key] = built
            return built

    @staticmethod
    def _candidate_indices(
        index: _WorkspaceIndex,
        document_id: Optional[str],
        allowed_document_ids: Optional[Sequence[str]],
    ) -> Optional[np.ndarray]:
        """Return filtered record index array, or None when all workspace chunks are eligible."""
        if document_id is None and allowed_document_ids is None:
            return None
        allowed_set = set(allowed_document_ids) if allowed_document_ids is not None else None
        if document_id is not None and allowed_set is not None and document_id not in allowed_set:
            return np.empty(0, dtype=np.int64)
        selected = [
            i
            for i, did in enumerate(index.doc_ids)
            if (document_id is None or did == document_id)
            and (allowed_set is None or did in allowed_set)
        ]
        return np.asarray(selected, dtype=np.int64)

    def similarity_search(
        self,
        query_vector: List[float],
        workspace_id: str,
        top_k: int,
        db: Session,
        document_id: Optional[str] = None,
        allowed_document_ids: Optional[Sequence[str]] = None,
    ) -> List[Tuple[Chunk, float]]:
        """
        Execute dense vector similarity search scoped to workspace and pre-filtered document ACLs.
        Uses native pgvector if on PostgreSQL, or cached BLAS NumPy dot product on SQLite.
        """
        if allowed_document_ids is not None and len(allowed_document_ids) == 0:
            return []

        dialect_name = db.bind.dialect.name if db.bind else ""

        if dialect_name == "postgresql":
            try:
                query_str = """
                    SELECT c.id, c.document_id, c.workspace_id, c.chunk_index,
                           c.content, c.chunk_metadata, c.embedding, c.created_at,
                           1 - (c.embedding <=> CAST(:query_vec AS vector)) AS score
                    FROM chunks c
                    WHERE c.workspace_id = :workspace_id
                """
                params = {"query_vec": query_vector, "workspace_id": workspace_id, "top_k": top_k}
                if document_id:
                    query_str += " AND c.document_id = :document_id"
                    params["document_id"] = document_id
                if allowed_document_ids is not None:
                    query_str += " AND c.document_id = ANY(:allowed_document_ids)"
                    params["allowed_document_ids"] = list(allowed_document_ids)
                query_str += " ORDER BY c.embedding <=> CAST(:query_vec AS vector) ASC LIMIT :top_k"

                rows = db.execute(text(query_str), params).fetchall()
                results = []
                for row in rows:
                    chunk = Chunk(
                        id=row[0],
                        document_id=row[1],
                        workspace_id=row[2],
                        chunk_index=row[3],
                        content=row[4],
                        chunk_metadata=row[5] or {},
                        embedding=row[6],
                        created_at=row[7],
                    )
                    results.append((chunk, float(row[8])))
                return results
            except Exception as e:
                logger.warning(f"Native pgvector search failed ({e}), falling back to in-memory similarity")

        index = self._get_workspace_index(workspace_id, db)
        if index is not None:
            if not index.records or index.norm_matrix is None or index.valid_vec_mask is None:
                return []
            q_arr = np.asarray(query_vector, dtype=np.float32)
            q_norm = float(np.linalg.norm(q_arr))
            if q_norm == 0.0 or len(q_arr) != index.norm_matrix.shape[1]:
                return []
            q_unit = q_arr / q_norm

            cand_idx = self._candidate_indices(index, document_id, allowed_document_ids)
            if cand_idx is None:
                valid_idx = np.flatnonzero(index.valid_vec_mask)
            else:
                if len(cand_idx) == 0:
                    return []
                valid_idx = cand_idx[index.valid_vec_mask[cand_idx]]
            if len(valid_idx) == 0:
                return []

            scores = index.norm_matrix[valid_idx] @ q_unit
            k = min(top_k, len(scores))
            if k < len(scores):
                part = np.argpartition(scores, -k)[-k:]
                order = part[np.argsort(scores[part])[::-1]]
            else:
                order = np.argsort(scores)[::-1]
            return [(index.records[int(valid_idx[p])].to_chunk(), float(scores[p])) for p in order]

        # Dirty-session uncached fallback
        query = db.query(Chunk).filter(Chunk.workspace_id == workspace_id)
        if document_id:
            query = query.filter(Chunk.document_id == document_id)
        if allowed_document_ids is not None:
            query = query.filter(Chunk.document_id.in_(list(allowed_document_ids)))
        chunks = query.all()

        scored_chunks: List[Tuple[Chunk, float]] = []
        for ch in chunks:
            if ch.embedding:
                score = self.cosine_similarity(query_vector, ch.embedding)
                scored_chunks.append((ch, score))

        scored_chunks.sort(key=lambda x: x[1], reverse=True)
        return scored_chunks[:top_k]

    def sparse_search(
        self,
        query: str,
        workspace_id: str,
        top_k: int,
        db: Session,
        document_id: Optional[str] = None,
        allowed_document_ids: Optional[Sequence[str]] = None,
    ) -> List[Tuple[Chunk, float]]:
        """
        Execute sparse lexical BM25-style keyword search over ACL-permitted chunk contents.
        Uses pre-tokenized inverted postings cache when available.
        """
        if allowed_document_ids is not None and len(allowed_document_ids) == 0:
            return []

        raw_tokens = _tokenize_text(query)
        filtered_terms = [t for t in raw_tokens if t not in _LEXICAL_STOPWORDS and len(t) > 2]
        terms = filtered_terms if filtered_terms else raw_tokens
        if not terms:
            terms = [query.lower().strip()]

        index = self._get_workspace_index(workspace_id, db)
        if index is not None:
            if not index.records:
                return []
            cand_idx = self._candidate_indices(index, document_id, allowed_document_ids)
            if cand_idx is not None:
                if len(cand_idx) == 0:
                    return []
                eligible_set = set(int(i) for i in cand_idx)
                n_docs = len(cand_idx)
                avg_len = float(index.doc_lens[cand_idx].mean()) if n_docs > 0 else 1.0
                avg_len = max(avg_len, 1.0)
            else:
                eligible_set = None
                n_docs = len(index.records)
                avg_len = index.avg_doc_len

            k1 = 1.5
            b = 0.75
            scores_by_idx: Dict[int, float] = {}
            for t in terms:
                posting = index.postings.get(t)
                if not posting:
                    continue
                if eligible_set is not None:
                    matched = [(idx, tf) for idx, tf in posting if idx in eligible_set]
                else:
                    matched = posting
                n_t = len(matched)
                if n_t == 0:
                    continue
                idf = math.log((n_docs - n_t + 0.5) / (n_t + 0.5) + 1.0)
                for idx, tf in matched:
                    dlen = float(index.doc_lens[idx])
                    num = tf * (k1 + 1.0)
                    denom = tf + k1 * (1.0 - b + b * (dlen / avg_len))
                    scores_by_idx[idx] = scores_by_idx.get(idx, 0.0) + idf * (num / max(0.001, denom))

            if not scores_by_idx:
                return []
            top_items = sorted(scores_by_idx.items(), key=lambda x: x[1], reverse=True)[:top_k]
            return [(index.records[idx].to_chunk(), float(sc)) for idx, sc in top_items]

        # Dirty-session uncached fallback
        base_query = db.query(Chunk).filter(Chunk.workspace_id == workspace_id)
        if document_id:
            base_query = base_query.filter(Chunk.document_id == document_id)
        if allowed_document_ids is not None:
            base_query = base_query.filter(Chunk.document_id.in_(list(allowed_document_ids)))
        chunks = base_query.all()
        if not chunks:
            return []

        n_docs = len(chunks)
        df = {t: 0 for t in terms}
        chunk_words_list = []
        avg_doc_len = 0.0
        for ch in chunks:
            words = _tokenize_text(ch.content)
            chunk_words_list.append(words)
            avg_doc_len += len(words)
            word_set = set(words)
            for t in terms:
                if t in word_set:
                    df[t] += 1

        avg_doc_len = avg_doc_len / max(1, n_docs)
        k1 = 1.5
        b = 0.75
        scored_chunks: List[Tuple[Chunk, float]] = []
        for ch, words in zip(chunks, chunk_words_list):
            doc_len = len(words)
            score = 0.0
            word_counts: Dict[str, int] = {}
            for w in words:
                word_counts[w] = word_counts.get(w, 0) + 1
            for t in terms:
                n_t = df[t]
                if n_t == 0:
                    continue
                idf = math.log((n_docs - n_t + 0.5) / (n_t + 0.5) + 1.0)
                tf = word_counts.get(t, 0)
                num = tf * (k1 + 1.0)
                denom = tf + k1 * (1.0 - b + b * (doc_len / avg_doc_len))
                score += idf * (num / max(0.001, denom))
            if score > 0:
                scored_chunks.append((ch, score))

        scored_chunks.sort(key=lambda x: x[1], reverse=True)
        return scored_chunks[:top_k]


vector_repo = VectorRepository()
