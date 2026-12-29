"""Deterministic query rewriting & multi-hop decomposition for incident questions."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List

_SRE_SYNONYMS: Dict[str, List[str]] = {
    "db": ["database", "postgresql", "postgres", "connection pool"],
    "oom": ["out of memory", "memory limit", "heap"],
    "p95": ["latency", "tail latency"],
    "p99": ["latency", "tail latency"],
    "5xx": ["500", "502", "503", "504", "error rate"],
    "k8s": ["kubernetes", "pod", "deployment"],
    "jwt": ["token", "authentication", "auth"],
    "tls": ["ssl", "certificate", "handshake"],
    "mttr": ["mean time to recovery", "resolution time"],
    "rto": ["recovery time objective"],
    "cdn": ["cloudflare", "cache", "edge"],
    "dns": ["resolution", "nameserver"],
}

_SPLIT_PATTERNS = re.compile(
    r"\b(?:and how did|and what|versus|vs\.?|compared to|as well as|after that|then why|also)\b",
    re.IGNORECASE,
)


@dataclass
class QueryPlan:
    original_query: str
    normalized_query: str
    sub_queries: List[str] = field(default_factory=list)
    expanded_terms: List[str] = field(default_factory=list)
    is_multi_hop: bool = False

    def to_trace_dict(self) -> Dict[str, object]:
        return {
            "original_query": self.original_query,
            "normalized_query": self.normalized_query,
            "sub_queries": self.sub_queries,
            "expanded_terms": self.expanded_terms,
            "is_multi_hop": self.is_multi_hop,
        }


def rewrite_and_decompose(query: str) -> QueryPlan:
    """Rewrite acronyms and split multi-hop incident queries into focused sub-queries."""
    orig = (query or "").strip()
    normalized = re.sub(r"\s+", " ", orig)
    lower_tokens = re.findall(r"[a-zA-Z0-9_\-]{2,}", normalized.lower())

    expanded: List[str] = []
    for tok in lower_tokens:
        for syn in _SRE_SYNONYMS.get(tok, []):
            if syn not in expanded and syn not in normalized.lower():
                expanded.append(syn)

    parts = [p.strip(" ,;?.") for p in _SPLIT_PATTERNS.split(normalized) if len(p.strip(" ,;?.")) >= 6]
    sub_queries: List[str] = []
    if len(parts) > 1:
        sub_queries = parts[:4]
    elif re.search(r"\b(timeline|root cause|impact|mitigation|resolution)\b", normalized, re.IGNORECASE) and (
        "," in normalized or " and " in normalized.lower()
    ):
        for aspect in ("root cause", "timeline", "mitigation", "impact"):
            if aspect in normalized.lower():
                sub_queries.append(f"{normalized} [{aspect}]")
    if not sub_queries:
        sub_queries = [normalized]

    # Add synonym-expanded variant as final sub-query when helpful
    if expanded and len(sub_queries) < 4:
        expanded_q = f"{normalized} {' '.join(expanded[:3])}"
        if expanded_q != normalized:
            sub_queries.append(expanded_q)

    return QueryPlan(
        original_query=orig,
        normalized_query=normalized,
        sub_queries=sub_queries[:4],
        expanded_terms=expanded[:6],
        is_multi_hop=len(sub_queries) > 1,
    )
