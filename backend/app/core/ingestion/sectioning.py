"""
Sectioning (improve02 §5.4): replaces the old silent 14,000-character truncation.

1. Structure first: Markdown / DOCX headings, numbered headings and short ALL-CAPS lines in PDFs.
2. Fallback: paragraph-aligned ~3,000-char chunks with a 200-char overlap.
3. Deterministic role tagging: glossary, revision history, TOC, references, appendix, legal -> NON_REQUIREMENT.
"""
import re
from dataclasses import dataclass
from typing import List, Optional

from app.core.ingestion.extract import Extracted

CHUNK_CHARS = 3000
CHUNK_OVERLAP = 200
MAX_SECTION_CHARS = 6000  # a heading section larger than this is split into chunks

_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_NUMBERED_HEADING = re.compile(r"^(\d+(?:\.\d+){0,3})\.?\s+([A-Z][^\n]{1,80})$")
_CAPS_HEADING = re.compile(r"^[A-Z][A-Z0-9 &/\-:,()']{3,70}$")

_NON_REQUIREMENT = re.compile(
    r"\b(glossary|definitions?|revision history|change ?log|document history|table of contents|contents|"
    r"references?|bibliography|appendix|annex|legal|copyright|license|licence|disclaimer|acknowledg(e)?ments?|"
    r"sign[- ]?off|approvals?)\b",
    re.IGNORECASE,
)
_CONTEXT = re.compile(r"\b(background|introduction|overview|purpose|about|executive summary|vision)\b", re.IGNORECASE)


@dataclass
class Section:
    ordinal: int
    heading: Optional[str]
    text: str
    page_start: Optional[int]
    page_end: Optional[int]
    role: str          # REQUIREMENTS | CONTEXT | NON_REQUIREMENT
    included: bool

    @property
    def char_count(self) -> int:
        return len(self.text)


def _heading_of(line: str, is_pdf: bool) -> Optional[str]:
    stripped = line.strip()
    if not stripped or len(stripped) > 90:
        return None
    m = _MD_HEADING.match(stripped)
    if m:
        return m.group(2).strip()
    if is_pdf:
        m = _NUMBERED_HEADING.match(stripped)
        if m and _looks_like_title(m.group(2)):
            return f"{m.group(1)} {m.group(2)}".strip()
        # Single ALL-CAPS words are usually table cells (UUID, VARCHAR), not headings.
        if _CAPS_HEADING.match(stripped) and 2 <= len(stripped.split()) <= 8:
            return stripped.title()
    return None


def _looks_like_title(text: str) -> bool:
    """
    Numbered list items ("1 Persistent Memory: retains history, ...") look like numbered headings.
    Real headings don't end with a colon and are mostly Title Case.
    """
    text = text.strip()
    if text.endswith(":") or text.endswith(","):
        return False
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z'’\-]*", text) if len(w) > 3]
    if not words:
        return len(text) >= 3
    upper = sum(1 for w in words if w[0].isupper())
    return upper / len(words) >= 0.6


def _role_for(heading: Optional[str]) -> str:
    if heading and _NON_REQUIREMENT.search(heading):
        return "NON_REQUIREMENT"
    if heading and _CONTEXT.search(heading):
        return "CONTEXT"
    return "REQUIREMENTS"


def _chunk(text: str) -> List[str]:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: List[str] = []
    current = ""
    for para in paragraphs:
        while len(para) > CHUNK_CHARS:  # a single enormous paragraph
            head, para = para[:CHUNK_CHARS], para[CHUNK_CHARS - CHUNK_OVERLAP:]
            if current:
                chunks.append(current)
                current = ""
            chunks.append(head)
        if current and len(current) + len(para) + 2 > CHUNK_CHARS:
            chunks.append(current)
            overlap = current[-CHUNK_OVERLAP:]
            current = f"{overlap}\n\n{para}" if overlap else para
        else:
            current = f"{current}\n\n{para}" if current else para
    if current:
        chunks.append(current)
    return chunks


def split_sections(extracted: Extracted, *, is_pdf: bool) -> List[Section]:
    raw: List[dict] = []
    current = {"heading": None, "lines": [], "page_start": None, "page_end": None}

    def flush():
        body = "\n".join(current["lines"]).strip()
        if body or current["heading"]:
            raw.append({**current, "text": body})

    for page in extracted.pages:
        for line in page.text.splitlines():
            heading = _heading_of(line, is_pdf)
            if heading:
                flush()
                current = {"heading": heading, "lines": [], "page_start": page.number, "page_end": page.number}
                continue
            if current["page_start"] is None:
                current["page_start"] = page.number
            current["page_end"] = page.number
            current["lines"].append(line)
    flush()

    # No usable structure -> chunk the whole text.
    structured = [r for r in raw if r["heading"]]
    if len(structured) < 2:
        return [
            Section(ordinal=i, heading=None, text=chunk, page_start=None, page_end=None,
                    role="REQUIREMENTS", included=True)
            for i, chunk in enumerate(_chunk(extracted.text))
        ]

    sections: List[Section] = []
    for r in raw:
        if not r["text"]:
            continue  # heading immediately followed by another heading
        role = _role_for(r["heading"])
        pieces = _chunk(r["text"]) if len(r["text"]) > MAX_SECTION_CHARS else [r["text"]]
        for n, piece in enumerate(pieces):
            heading = r["heading"] if len(pieces) == 1 else f"{r['heading'] or 'Section'} (part {n + 1})"
            sections.append(Section(
                ordinal=len(sections), heading=heading, text=piece, page_start=r["page_start"],
                page_end=r["page_end"], role=role, included=role != "NON_REQUIREMENT",
            ))
    return sections
