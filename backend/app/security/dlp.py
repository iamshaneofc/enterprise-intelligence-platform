"""Phase 3 DLP: deterministic secret and PII detection + pre-indexing masking."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Tuple


def _luhn_valid(digits: str) -> bool:
    nums = [int(c) for c in digits if c.isdigit()]
    if not (13 <= len(nums) <= 19):
        return False
    checksum = 0
    parity = len(nums) % 2
    for idx, n in enumerate(nums):
        if idx % 2 == parity:
            n *= 2
            if n > 9:
                n -= 9
        checksum += n
    return checksum % 10 == 0


_DLP_RULES: List[Tuple[str, re.Pattern[str]]] = [
    (
        "PRIVATE_KEY",
        re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"),
    ),
    ("AWS_ACCESS_KEY", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("API_TOKEN", re.compile(r"\b(?:sk-proj-|sk-ant-|ghp_|github_pat_|xox[bpa]-)[A-Za-z0-9_\-]{12,}\b")),
    ("BEARER_TOKEN", re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]{20,}=*")),
    ("SSN", re.compile(r"\b(?!000|666|9\d{2})\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")),
    ("PHONE_US", re.compile(r"(?:\+1[-.\s]?)?\(\d{3}\)[-.\s]?\d{3}[-.\s]\d{4}\b")),
    (
        "PERSONAL_EMAIL",
        re.compile(r"\b[a-zA-Z0-9_.+-]+@(?:gmail|yahoo|hotmail|outlook|icloud|proton)\.com\b", re.IGNORECASE),
    ),
]

_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")


@dataclass
class DLPScanResult:
    sanitized_text: str
    findings_count: int = 0
    redacted_types: List[str] = field(default_factory=list)
    counts_by_type: Dict[str, int] = field(default_factory=dict)


def scan_and_mask_text(text: str, mask_all_emails: bool = False) -> DLPScanResult:
    """Detect and mask secrets & PII before document chunks/embeddings are stored."""
    if not text:
        return DLPScanResult(sanitized_text=text)

    counts: Dict[str, int] = {}
    out = text

    for label, pattern in _DLP_RULES:
        matches = pattern.findall(out)
        if matches:
            counts[label] = counts.get(label, 0) + len(matches)
            out = pattern.sub(f"[REDACTED:{label}]", out)

    if mask_all_emails:
        email_re = re.compile(r"\b[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+\b")
        matches = email_re.findall(out)
        if matches:
            counts["EMAIL"] = counts.get("EMAIL", 0) + len(matches)
            out = email_re.sub("[REDACTED:EMAIL]", out)

    # Luhn-validated payment cards (avoids masking arbitrary long IDs/timestamps)
    def _mask_card(m: re.Match[str]) -> str:
        raw = m.group(0)
        digits = "".join(c for c in raw if c.isdigit())
        if _luhn_valid(digits):
            counts["CREDIT_CARD"] = counts.get("CREDIT_CARD", 0) + 1
            return "[REDACTED:CREDIT_CARD]"
        return raw

    out = _CARD_CANDIDATE_RE.sub(_mask_card, out)

    total = sum(counts.values())
    return DLPScanResult(
        sanitized_text=out,
        findings_count=total,
        redacted_types=sorted(counts.keys()),
        counts_by_type=counts,
    )
