"""
Document ingestion guardrails (improve02 §5).

`inspect_upload(data, filename)` runs the deterministic checks (size, real type, extraction, scanned PDF,
text quality, ceilings), sectioning and the injection scan. It never calls a model and raises
IngestionRejected with a specific code and user-facing message.
"""
import hashlib
from dataclasses import dataclass
from typing import Dict, List

from app.core.ingestion.detect import DetectedType, detect_type
from app.core.ingestion.errors import LIMITS, IngestionRejected
from app.core.ingestion.extract import Extracted, ExtractedPage, decode_text, extract_docx, extract_pdf
from app.core.ingestion.injection import scan_injection
from app.core.ingestion.quality import TextStats, enforce_quality
from app.core.ingestion.sectioning import Section, split_sections


@dataclass
class InspectedDocument:
    detected: DetectedType
    sha256: str
    size_bytes: int
    stats: TextStats
    sections: List[Section]
    injection_flags: List[Dict]
    text: str


def _finish(detected: DetectedType, raw: bytes, extracted: Extracted) -> InspectedDocument:
    is_pdf = detected.kind == "pdf"
    stats = enforce_quality(extracted, is_pdf=is_pdf)
    sections = split_sections(extracted, is_pdf=is_pdf)
    flags: List[Dict] = []
    for s in sections:
        flags.extend(scan_injection(s.ordinal, s.text))
    return InspectedDocument(
        detected=detected, sha256=hashlib.sha256(raw).hexdigest(), size_bytes=len(raw), stats=stats,
        sections=sections, injection_flags=flags, text=extracted.text,
    )


def inspect_upload(data: bytes, filename: str = "") -> InspectedDocument:
    if not data:
        raise IngestionRejected("EMPTY")
    if len(data) > LIMITS["max_bytes"]:
        raise IngestionRejected("TOO_LARGE", {"bytes": len(data)})
    detected = detect_type(data)
    if detected.kind == "pdf":
        extracted = extract_pdf(data)
    elif detected.kind == "docx":
        extracted = extract_docx(data)
    elif detected.kind == "text":
        extracted = decode_text(data)
    elif detected.kind == "unknown":
        # Unrecognised binary content (often a binary file renamed to .txt/.md).
        raise IngestionRejected("GARBLED_TEXT", {"reason": "binary content"})
    else:
        raise IngestionRejected("UNSUPPORTED_TYPE", {"detected": detected.label, "kind": detected.kind})
    return _finish(detected, data, extracted)


def inspect_text(text: str) -> InspectedDocument:
    raw = (text or "").encode("utf-8")
    if not raw.strip():
        raise IngestionRejected("EMPTY")
    if len(raw) > LIMITS["max_bytes"]:
        raise IngestionRejected("TOO_LARGE", {"bytes": len(raw)})
    detected = DetectedType("text", "pasted text", "text/plain")
    return _finish(detected, raw, Extracted(pages=[ExtractedPage(1, text.replace("\r\n", "\n"))]))


__all__ = ["inspect_upload", "inspect_text", "InspectedDocument", "IngestionRejected", "Section"]
