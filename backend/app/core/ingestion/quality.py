"""Text quality checks (improve02 §5.2 steps 4-6). Deterministic and fast."""
import re
from dataclasses import dataclass
from typing import Optional

from app.core.ingestion.errors import LIMITS, IngestionRejected
from app.core.ingestion.extract import Extracted

_WORD = re.compile(r"[^\W\d_]{2,}", re.UNICODE)


@dataclass
class TextStats:
    chars: int
    words: int
    printable_ratio: float
    letter_ratio: float
    pages: Optional[int]
    empty_pages: int

    def as_dict(self):
        return {
            "chars": self.chars, "words": self.words, "printable_ratio": round(self.printable_ratio, 4),
            "letter_ratio": round(self.letter_ratio, 4), "pages": self.pages, "empty_pages": self.empty_pages,
        }


def compute_stats(extracted: Extracted) -> TextStats:
    text = extracted.text
    chars = len(text)
    if chars == 0:
        return TextStats(0, 0, 1.0, 0.0, extracted.page_count, len(extracted.pages))
    printable = sum(1 for ch in text if ch.isprintable() or ch in "\n\r\t")
    non_space = [ch for ch in text if not ch.isspace()]
    letters = sum(1 for ch in non_space if ch.isalpha())
    empty_pages = sum(1 for p in extracted.pages if len(p.text.strip()) < 20)
    return TextStats(
        chars=chars,
        words=len(_WORD.findall(text)),
        printable_ratio=printable / chars,
        letter_ratio=letters / max(1, len(non_space)),
        pages=extracted.page_count,
        empty_pages=empty_pages,
    )


def enforce_quality(extracted: Extracted, *, is_pdf: bool) -> TextStats:
    stats = compute_stats(extracted)
    if is_pdf and stats.pages:
        if stats.pages > LIMITS["max_pages"]:
            raise IngestionRejected("TOO_LONG", {"pages": stats.pages})
        if stats.pages and stats.empty_pages / stats.pages > 0.8:
            raise IngestionRejected("SCANNED_PDF", {"pages": stats.pages, "empty_pages": stats.empty_pages})
    if stats.chars == 0:
        raise IngestionRejected("EMPTY")
    if stats.printable_ratio < 0.95 or stats.letter_ratio < 0.5:
        raise IngestionRejected("GARBLED_TEXT", {"printable_ratio": round(stats.printable_ratio, 3),
                                                 "letter_ratio": round(stats.letter_ratio, 3)})
    if stats.words < LIMITS["min_words"]:
        raise IngestionRejected("TOO_SHORT", {"words": stats.words})
    if stats.chars > LIMITS["max_chars"]:
        raise IngestionRejected("TOO_LONG", {"chars": stats.chars})
    return stats
