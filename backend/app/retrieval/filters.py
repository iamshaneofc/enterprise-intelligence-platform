"""Pre-retrieval metadata filter model & matcher (ACL-ready boundary)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Optional


@dataclass
class RetrievalFilters:
    """Metadata filters enforced strictly BEFORE retrieval ranking."""
    source: Optional[str] = None
    date_from: Optional[str] = None
    date_to: Optional[str] = None
    service: Optional[str] = None
    severity: Optional[str] = None
    owner: Optional[str] = None
    doc_type: Optional[str] = None
    include_superseded: bool = True

    def is_empty(self) -> bool:
        return (
            not any([self.source, self.date_from, self.date_to, self.service, self.severity, self.owner, self.doc_type])
            and self.include_superseded
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "date_from": self.date_from,
            "date_to": self.date_to,
            "service": self.service,
            "severity": self.severity,
            "owner": self.owner,
            "doc_type": self.doc_type,
            "include_superseded": self.include_superseded,
        }


def _parse_iso_date(raw: Any) -> Optional[datetime]:
    if not raw:
        return None
    s = str(raw).strip().replace("Z", "+00:00")
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=None)
    except ValueError:
        return None


def matches_filters(doc_metadata: Optional[Dict[str, Any]], filters: Optional[RetrievalFilters]) -> bool:
    """Return True if document metadata satisfies every active filter."""
    if not filters or filters.is_empty():
        return True
    meta = doc_metadata or {}

    if not filters.include_superseded and bool(meta.get("is_superseded", False)):
        return False

    for field_name in ("source", "service", "severity", "owner", "doc_type"):
        wanted = getattr(filters, field_name)
        if wanted:
            actual = str(meta.get(field_name) or "").strip().lower()
            if wanted.strip().lower() not in actual:
                return False

    if filters.date_from or filters.date_to:
        doc_dt = _parse_iso_date(meta.get("effective_date") or meta.get("incident_date") or meta.get("created_at"))
        if doc_dt is None:
            return False
        if filters.date_from:
            from_dt = _parse_iso_date(filters.date_from)
            if from_dt and doc_dt < from_dt:
                return False
        if filters.date_to:
            to_dt = _parse_iso_date(filters.date_to)
            if to_dt and doc_dt > to_dt:
                return False

    return True
