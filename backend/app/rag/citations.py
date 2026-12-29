"""Short citation aliasing and resolution map."""
import re
from typing import List, Dict
from backend.app.retrieval.hybrid import RetrievedChunk
from backend.app.schemas.chat import CitationResponse


class CitationMap:
    """Maintains mapping from short LLM prompt aliases ([c_0], [c_1]) to database entities."""

    def __init__(self, retrieved_chunks: List[RetrievedChunk]):
        self._map: Dict[str, CitationResponse] = {}
        for idx, r in enumerate(retrieved_chunks):
            marker = f"[c_{idx}]"
            snippet = r.chunk.content.strip().replace("\n", " ")[:200]
            doc_meta = getattr(r, "doc_metadata", None) or {}
            eff_date = doc_meta.get("effective_date") or doc_meta.get("incident_date")
            is_sup = bool(getattr(r, "is_superseded", False) or doc_meta.get("is_superseded", False))
            ver = getattr(r, "version", None) or (str(doc_meta.get("version")) if doc_meta.get("version") is not None else None)
            title = f"{r.document_title} [Superseded]" if is_sup and "[Superseded]" not in r.document_title else r.document_title
            self._map[marker] = CitationResponse(
                marker=marker,
                document_id=r.chunk.document_id,
                document_title=title,
                chunk_id=r.chunk.id,
                snippet=snippet,
                score=r.score,
                version=ver,
                effective_date=str(eff_date) if eff_date else None,
                is_superseded=is_sup,
                rerank_score=getattr(r, "rerank_score", None),
            )

    def resolve(self, answer_text: str) -> List[CitationResponse]:
        """Extract cited markers from answer and return matching structured citations."""
        found_markers = re.findall(r"\[c_\d+\]", answer_text)
        resolved: List[CitationResponse] = []
        seen = set()

        for marker in found_markers:
            if marker in self._map and marker not in seen:
                resolved.append(self._map[marker])
                seen.add(marker)

        return resolved

