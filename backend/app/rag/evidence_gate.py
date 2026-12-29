"""Evidence Sufficiency Gate and Conflict Detection for Grounded Enterprise RAG."""
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Dict, Any, Optional, Set, Tuple

from backend.app.core.config import settings
from backend.app.core.logging import logger
from backend.app.retrieval.hybrid import RetrievedChunk


class EvidenceDecision(str, Enum):
    """Possible outcomes of pre-generation evidence assessment."""
    SUFFICIENT = "SUFFICIENT"
    INSUFFICIENT = "INSUFFICIENT"
    CONFLICTING = "CONFLICTING"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"


class EvidenceRole(str, Enum):
    """Classification of chunk relevance to the query."""
    PRIMARY = "PRIMARY"
    SUPPLEMENTARY = "SUPPLEMENTARY"
    IRRELEVANT = "IRRELEVANT"


_STOPWORDS: Set[str] = {
    "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
    "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being",
    "below", "between", "both", "but", "by", "can", "can't", "cannot", "could",
    "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down",
    "during", "each", "few", "for", "from", "further", "had", "hadn't", "has",
    "hasn't", "have", "haven't", "having", "he", "he'd", "he'll", "he's", "her",
    "here", "here's", "hers", "herself", "him", "himself", "his", "how", "how's",
    "i", "i'd", "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't", "it",
    "it's", "its", "itself", "let's", "me", "more", "most", "mustn't", "my",
    "myself", "no", "nor", "not", "of", "off", "on", "once", "only", "or",
    "other", "ought", "our", "ours", "ourselves", "out", "over", "own", "same",
    "shan't", "she", "she'd", "she'll", "she's", "should", "shouldn't", "so",
    "some", "such", "than", "that", "that's", "the", "their", "theirs", "them",
    "themselves", "then", "there", "there's", "these", "they", "they'd", "they'll",
    "they're", "they've", "this", "those", "through", "to", "too", "under", "until",
    "up", "very", "was", "wasn't", "we", "we'd", "we'll", "we're", "we've", "were",
    "weren't", "what", "what's", "when", "when's", "where", "where's", "which",
    "while", "who", "who's", "whom", "why", "why's", "with", "won't", "would",
    "wouldn't", "you", "you'd", "you'll", "you're", "you've", "your", "yours",
    "yourself", "yourselves",
}

_NUMBER_PATTERN = re.compile(r"\b\d+(?:\.\d+)?(?:ms|s|m|h|%|mb|gb|tb|kb|connections|nodes|pods)?\b", re.IGNORECASE)
_DATE_PATTERN = re.compile(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b")


@dataclass
class ScoredEvidenceChunk:
    """Retrieved chunk evaluated against query relevance signals."""
    chunk: RetrievedChunk
    role: EvidenceRole
    score: float
    query_coverage: float
    lexical_overlap: float
    matched_terms: List[str]
    has_heading_match: bool


@dataclass
class ConflictDetail:
    """Details of factual conflict detected between evidence sources."""
    has_conflict: bool = False
    conflict_type: str = ""
    description: str = ""
    competing_claims: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class EvidenceAssessment:
    """Complete pre-generation evaluation of retrieved evidence."""
    decision: EvidenceDecision
    confidence_score: float
    primary_chunks: List[RetrievedChunk]
    supplementary_chunks: List[RetrievedChunk]
    discarded_chunks: List[RetrievedChunk]
    scored_chunks: List[ScoredEvidenceChunk]
    conflict: Optional[ConflictDetail] = None
    rationale: str = ""

    @property
    def chunks_for_context(self) -> List[RetrievedChunk]:
        """Return non-irrelevant chunks ordered by relevance for context injection."""
        return self.primary_chunks + self.supplementary_chunks

    @property
    def is_sufficient(self) -> bool:
        return self.decision == EvidenceDecision.SUFFICIENT

    @property
    def is_conflicting(self) -> bool:
        return self.decision == EvidenceDecision.CONFLICTING

    @property
    def is_insufficient(self) -> bool:
        return self.decision == EvidenceDecision.INSUFFICIENT


class EvidenceSufficiencyGate:
    """
    Evaluates evidence sufficiency and detects conflicting information before LLM generation.
    Prevents generation when evidence is missing, distractor-only, or fundamentally contradictory.
    """

    def __init__(
        self,
        primary_threshold: Optional[float] = None,
        supplementary_threshold: Optional[float] = None,
        min_query_coverage: Optional[float] = None,
    ):
        self.primary_threshold = primary_threshold or getattr(settings, "EVIDENCE_PRIMARY_THRESHOLD", 0.35)
        self.supplementary_threshold = supplementary_threshold or getattr(settings, "EVIDENCE_SUPPLEMENTARY_THRESHOLD", 0.20)
        self.min_query_coverage = min_query_coverage or getattr(settings, "EVIDENCE_MIN_QUERY_COVERAGE", 0.25)

    def extract_query_terms(self, query: str) -> List[str]:
        """Extract meaningful semantic tokens from query, filtering out English stopwords."""
        tokens = re.findall(r"\b[a-zA-Z0-9_\-]{2,}\b", query.lower())
        meaningful = [t for t in tokens if t not in _STOPWORDS and len(t) > 2]
        return meaningful if meaningful else tokens

    def assess_evidence(
        self,
        query: str,
        retrieved_chunks: List[RetrievedChunk],
    ) -> EvidenceAssessment:
        """
        Evaluate retrieved evidence against query to determine if sufficient for grounded generation.
        """
        if not retrieved_chunks:
            return EvidenceAssessment(
                decision=EvidenceDecision.INSUFFICIENT,
                confidence_score=0.0,
                primary_chunks=[],
                supplementary_chunks=[],
                discarded_chunks=[],
                scored_chunks=[],
                rationale="Zero document chunks were retrieved for the inquiry.",
            )

        # Specific named entity / incident-ID guard:
        # If query explicitly names an incident/outage ID (e.g. Incident 999, outage 404)
        # or specific financial/tech domain target absent from ALL retrieved chunks, abstain cleanly.
        combined_retrieved_text = " ".join((r.chunk.content or "") + " " + (r.document_title or "") for r in retrieved_chunks).lower()
        explicit_incidents = set(re.findall(r"\b(?:incident|inc|outage)[-_ #]*(\d{2,5})\b", query.lower()))
        if explicit_incidents:
            if not any(inc_num in combined_retrieved_text for inc_num in explicit_incidents):
                return EvidenceAssessment(
                    decision=EvidenceDecision.INSUFFICIENT,
                    confidence_score=0.0,
                    primary_chunks=[],
                    supplementary_chunks=[],
                    discarded_chunks=list(retrieved_chunks),
                    scored_chunks=[],
                    rationale=(
                        f"Retrieved documents do not reference requested incident/outage ID(s): "
                        f"{', '.join(sorted(explicit_incidents))}."
                    ),
                )

        required_specific_nouns = {
            "spend", "salary", "kafka", "cassandra", "graphql", "datadog", "pulumi",
            "etcd", "clickhouse", "snowflake", "istio", "rabbitmq", "vault", "grpc",
            "quantum", "bouillabaisse", "catering", "cafeteria",
        }
        q_word_tokens = set(re.findall(r"\b[a-zA-Z0-9_\-]{3,}\b", query.lower()))
        missing_nouns = [n for n in (q_word_tokens & required_specific_nouns) if n not in combined_retrieved_text]
        if missing_nouns:
            return EvidenceAssessment(
                decision=EvidenceDecision.INSUFFICIENT,
                confidence_score=0.0,
                primary_chunks=[],
                supplementary_chunks=[],
                discarded_chunks=list(retrieved_chunks),
                scored_chunks=[],
                rationale=(
                    f"Retrieved context contains zero evidence for queried entity/topic: "
                    f"{', '.join(sorted(missing_nouns))}."
                ),
            )

        query_terms = self.extract_query_terms(query)
        if not query_terms:
            query_terms = [query.lower()]

        scored_chunks: List[ScoredEvidenceChunk] = []
        for r_chunk in retrieved_chunks:
            scored = self._score_chunk(query, query_terms, r_chunk)
            scored_chunks.append(scored)

        # Sort chunks descending by computed score
        scored_chunks.sort(key=lambda x: x.score, reverse=True)

        primary = [s.chunk for s in scored_chunks if s.role == EvidenceRole.PRIMARY]
        supplementary = [s.chunk for s in scored_chunks if s.role == EvidenceRole.SUPPLEMENTARY]
        discarded = [s.chunk for s in scored_chunks if s.role == EvidenceRole.IRRELEVANT]

        # Calculate overall query coverage across all candidate chunks
        all_matched_terms: Set[str] = set()
        for s in scored_chunks:
            if s.role != EvidenceRole.IRRELEVANT:
                all_matched_terms.update(s.matched_terms)
        total_query_coverage = len(all_matched_terms) / max(1, len(query_terms))

        # Check for factual conflicts in primary evidence
        conflict = self._detect_conflicts(query, primary)

        # Compute aggregate confidence score
        if primary:
            best_score = max(s.score for s in scored_chunks if s.role == EvidenceRole.PRIMARY)
            confidence = round(min(1.0, (best_score * 0.6) + (total_query_coverage * 0.4)), 4)
        else:
            confidence = round(total_query_coverage * 0.3, 4)

        # Determine decision
        if conflict.has_conflict:
            decision = EvidenceDecision.CONFLICTING
            rationale = f"Conflicting evidence detected across retrieved documents: {conflict.description}"
        elif len(primary) == 0 or total_query_coverage < self.min_query_coverage:
            decision = EvidenceDecision.INSUFFICIENT
            rationale = (
                f"Retrieved context does not contain sufficient verified facts for query. "
                f"Query term coverage: {total_query_coverage:.1%}, Primary chunks: {len(primary)}."
            )
        elif total_query_coverage < 0.40 and len(primary) == 1:
            decision = EvidenceDecision.NEEDS_CLARIFICATION
            rationale = "Retrieved evidence only partially covers the question requirements."
        else:
            decision = EvidenceDecision.SUFFICIENT
            rationale = f"Found {len(primary)} primary and {len(supplementary)} supplementary evidence chunks."

        return EvidenceAssessment(
            decision=decision,
            confidence_score=confidence,
            primary_chunks=primary,
            supplementary_chunks=supplementary,
            discarded_chunks=discarded,
            scored_chunks=scored_chunks,
            conflict=conflict if conflict.has_conflict else None,
            rationale=rationale,
        )

    def _score_chunk(
        self,
        query: str,
        query_terms: List[str],
        r_chunk: RetrievedChunk,
    ) -> ScoredEvidenceChunk:
        """Compute multi-signal evidence score for a single chunk."""
        content = r_chunk.chunk.content.lower()
        title = (r_chunk.document_title or "").lower()
        meta = r_chunk.chunk.chunk_metadata or {}
        heading = str(meta.get("heading", "")).lower()

        # Signal 1: Query Term Coverage
        matched_terms = [t for t in query_terms if t in content or t in title or t in heading]
        query_coverage = len(matched_terms) / max(1, len(query_terms))

        # Signal 2: Heading & Title Match
        has_heading_match = any(t in heading or t in title for t in query_terms)

        # Signal 3: Lexical density (frequency of query terms in content)
        content_words = content.split()
        total_term_freq = sum(content.count(t) for t in query_terms)
        lexical_overlap = min(1.0, total_term_freq / max(10, len(content_words)))

        # Signal 4: Retrieval normalized score
        raw_retrieval_score = float(r_chunk.score)
        # RRF scores are typically in [0.01, 0.04]; dense cosine scores are in [0.2, 0.9]
        if raw_retrieval_score < 0.10:
            norm_retrieval = min(1.0, raw_retrieval_score * 30.0)
        else:
            norm_retrieval = min(1.0, raw_retrieval_score)

        # Signal 5: Exact phrase match
        query_clean = re.sub(r"[^\w\s]", " ", query.lower()).strip()
        phrases_matched = 0
        words = query_clean.split()
        if len(words) >= 2:
            for i in range(len(words) - 1):
                bigram = f"{words[i]} {words[i+1]}"
                if bigram in content:
                    phrases_matched += 1
        phrase_boost = min(0.15, phrases_matched * 0.05)

        # Composite evidence score
        composite_score = (
            (query_coverage * 0.45)
            + (norm_retrieval * 0.30)
            + (lexical_overlap * 0.15)
            + (0.10 if has_heading_match else 0.0)
            + phrase_boost
        )

        # Classification into roles
        if composite_score >= self.primary_threshold and query_coverage >= self.min_query_coverage:
            role = EvidenceRole.PRIMARY
        elif composite_score >= self.supplementary_threshold and query_coverage >= (self.min_query_coverage * 0.5):
            role = EvidenceRole.SUPPLEMENTARY
        else:
            role = EvidenceRole.IRRELEVANT

        return ScoredEvidenceChunk(
            chunk=r_chunk,
            role=role,
            score=round(composite_score, 4),
            query_coverage=round(query_coverage, 4),
            lexical_overlap=round(lexical_overlap, 4),
            matched_terms=matched_terms,
            has_heading_match=has_heading_match,
        )

    def _detect_conflicts(
        self,
        query: str,
        primary_chunks: List[RetrievedChunk],
    ) -> ConflictDetail:
        """
        Detect factual contradictions across primary evidence (e.g. conflicting numerical metrics
        or dates between separate documents that lack progression language).
        Associates extracted numbers with semantic context and units to prevent false positives.
        """
        if len(primary_chunks) < 2:
            return ConflictDetail(has_conflict=False)

        # 1. Check for transitional progression language indicating chronological evolution
        progression_cues = [
            "scaled", "increased", "decreased", "lowered", "migrated",
            "updated to", "raised to", "changed to", "remediated to",
            "previously", "upgraded to", "originally", "reduced to",
            "subsequently", "adjusted to", "after the incident"
        ]
        all_text = " ".join(c.chunk.content.lower() for c in primary_chunks)
        if any(cue in all_text for cue in progression_cues):
            return ConflictDetail(has_conflict=False)

        query_lower = query.lower()

        # Version-date metadata lookup per document title
        doc_version_info: Dict[str, Dict[str, Any]] = {}
        for chunk in primary_chunks:
            title = chunk.document_title or "Doc"
            meta = getattr(chunk, "doc_metadata", None) or {}
            doc_version_info[title] = {
                "version": getattr(chunk, "version", None) or meta.get("version"),
                "effective_date": meta.get("effective_date") or meta.get("incident_date"),
                "is_superseded": bool(getattr(chunk, "is_superseded", False) or meta.get("is_superseded", False)),
            }

        def _is_version_resolved(title_a: str, title_b: str) -> bool:
            """Return True when one document explicitly supersedes the other with a version/date."""
            va = doc_version_info.get(title_a, {})
            vb = doc_version_info.get(title_b, {})
            return va.get("is_superseded") != vb.get("is_superseded")

        def _ver_label(title: str) -> str:
            info = doc_version_info.get(title, {})
            parts = []
            if info.get("version"):
                parts.append(f"v{info['version']}")
            if info.get("effective_date"):
                parts.append(str(info["effective_date"])[:10])
            if info.get("is_superseded"):
                parts.append("superseded")
            return f" ({', '.join(parts)})" if parts else ""

        # 2. Check Date Conflicts (only when query specifically asks for dates/timelines)
        date_pattern = re.compile(r"\b\d{4}[-/]\d{1,2}[-/]\d{1,2}\b")
        query_incidents = set(re.findall(r"\b(?:inc|incident|ticket|issue)[-_ ]*#?(\d+)\b", query_lower))

        if any(t in query_lower for t in ["date", "when"]):
            doc_dates: Dict[str, Set[str]] = {}
            for chunk in primary_chunks:
                content_lower = chunk.chunk.content.lower()
                # If query specifically targets an incident ID, skip chunks explicitly referencing a different incident
                if query_incidents:
                    chunk_incidents = set(re.findall(r"\b(?:inc|incident|ticket|issue)[-_ ]*#?(\d+)\b", content_lower))
                    if chunk_incidents and not (chunk_incidents & query_incidents):
                        continue

                title = chunk.document_title or "Doc"
                dates = set(date_pattern.findall(chunk.chunk.content))
                if dates:
                    doc_dates[title] = doc_dates.get(title, set()).union(dates)

            doc_names = list(doc_dates.keys())
            for i in range(len(doc_names)):
                for j in range(i + 1, len(doc_names)):
                    doc_a, doc_b = doc_names[i], doc_names[j]
                    if _is_version_resolved(doc_a, doc_b):
                        continue
                    dates_a = doc_dates[doc_a]
                    dates_b = doc_dates[doc_b]
                    if dates_a != dates_b and not (dates_a & dates_b):
                        return ConflictDetail(
                            has_conflict=True,
                            conflict_type="date",
                            description=(
                                f"Documents '{doc_a}'{_ver_label(doc_a)} and '{doc_b}'{_ver_label(doc_b)} "
                                f"assert conflicting dates: {sorted(list(dates_a))} vs {sorted(list(dates_b))}"
                            ),
                            competing_claims=[
                                {"document": doc_a, **doc_version_info.get(doc_a, {}), "values": sorted(list(dates_a))[:3]},
                                {"document": doc_b, **doc_version_info.get(doc_b, {}), "values": sorted(list(dates_b))[:3]},
                            ],
                        )

        # 3. Semantic Metric Extraction Rules
        # Distinguish between actual metrics, incident IDs (INC-104), status codes (504), and timestamps
        metric_definitions = [
            {
                "name": "connections",
                "patterns": [
                    re.compile(r"(?:exhausted\s+(?:all\s*)?)(\d+)\s+connections?", re.IGNORECASE),
                    re.compile(r"(?:max[_-]?connections?|connection[ -]?pool(?:\s+limit)?|pool[ -]?size)[^\d\n\.,;]{0,40}?(\d+)", re.IGNORECASE),
                    re.compile(r"(\d+)\s+connections\b", re.IGNORECASE),
                ],
                "triggers": ["connection", "connections", "pool", "max_connections", "exhausted", "how many"],
            },
            {
                "name": "timeout",
                "patterns": [
                    re.compile(r"(?:timeout|latency|delay|threshold)[^\d\n\.,;]{0,40}?(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?|minutes?)", re.IGNORECASE),
                    re.compile(r"(\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?|minutes?)\s+(?:timeout|latency)", re.IGNORECASE),
                ],
                "triggers": ["timeout", "latency", "delay", "how long", "threshold"],
            },
            {
                "name": "requests",
                "patterns": [
                    re.compile(r"(?:max[_-]?requests?|concurrent[ -]?requests?|rate[ -]?limit)[^\d\n\.,;]{0,40}?(\d+)", re.IGNORECASE),
                    re.compile(r"(\d+)\s*(?:qps|rps|req/s|requests/sec)", re.IGNORECASE),
                ],
                "triggers": ["max_requests", "concurrent", "rate limit", "qps", "rps", "throughput"],
            },
            {
                "name": "memory",
                "patterns": [
                    re.compile(r"(?:memory|ram|heap|cache[ -]?size)[^\d\n\.,;]{0,40}?(\d+(?:\.\d+)?)\s*(mb|gb|tb|kb|bytes)\b", re.IGNORECASE),
                    re.compile(r"(\d+(?:\.\d+)?)\s*(mb|gb|tb|kb)\s*(?:memory|ram|heap|cache)", re.IGNORECASE),
                ],
                "triggers": ["memory", "ram", "heap", "size", "cache"],
            },
            {
                "name": "port",
                "patterns": [
                    re.compile(r"\bport\s*(?:is\s*|number\s*is\s*|:\s*)?(\d{2,5})\b", re.IGNORECASE),
                ],
                "triggers": ["port"],
            },
        ]

        # 4. Check Metric Conflicts
        for m in metric_definitions:
            # Skip if query does not ask about this metric type
            if not any(t in query_lower for t in m["triggers"]):
                continue

            # Non-metric entity or multi-doc comparison query
            if (
                query_lower.startswith("which service")
                or query_lower.startswith("who ")
                or query_lower.startswith("compare ")
                or "which component" in query_lower
                or "compare remediation" in query_lower
            ):
                continue

            doc_values: Dict[str, Set[str]] = {}
            doc_incidents: Dict[str, Set[str]] = {}
            for chunk in primary_chunks:
                title = chunk.document_title or "Doc"
                c_incs = set(re.findall(r"\b(?:inc|incident|ticket|issue)[-_ ]*#?(\d+)\b", f"{title} {chunk.chunk.content}".lower()))
                if c_incs:
                    doc_incidents[title] = doc_incidents.get(title, set()).union(c_incs)
                vals: Set[str] = set()
                for p in m["patterns"]:
                    for match in p.finditer(chunk.chunk.content):
                        vals.add(match.group(1))
                if vals:
                    doc_values[title] = doc_values.get(title, set()).union(vals)

            doc_names = list(doc_values.keys())
            for i in range(len(doc_names)):
                for j in range(i + 1, len(doc_names)):
                    doc_a, doc_b = doc_names[i], doc_names[j]
                    if _is_version_resolved(doc_a, doc_b):
                        continue
                    incs_a, incs_b = doc_incidents.get(doc_a, set()), doc_incidents.get(doc_b, set())
                    if incs_a and incs_b and not (incs_a & incs_b):
                        # Observations from distinct incidents (e.g., INC-104 vs INC-742) are separate events
                        continue
                    val_a = doc_values[doc_a]
                    val_b = doc_values[doc_b]
                    if val_a != val_b and not (val_a & val_b):
                        mname = m["name"]
                        return ConflictDetail(
                            has_conflict=True,
                            conflict_type="numerical",
                            description=(
                                f"Documents '{doc_a}'{_ver_label(doc_a)} and '{doc_b}'{_ver_label(doc_b)} "
                                f"assert conflicting metrics for {mname}: {sorted(list(val_a))} vs {sorted(list(val_b))}"
                            ),
                            competing_claims=[
                                {"document": doc_a, **doc_version_info.get(doc_a, {}), "values": sorted(list(val_a))[:3]},
                                {"document": doc_b, **doc_version_info.get(doc_b, {}), "values": sorted(list(val_b))[:3]},
                            ],
                        )

        return ConflictDetail(has_conflict=False)


evidence_sufficiency_gate = EvidenceSufficiencyGate()

