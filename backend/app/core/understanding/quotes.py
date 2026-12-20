"""
Deterministic quote verification (improve02 §6.1.3): the core hallucination check.

A requirement is only trusted if the quote the model gave can be found in the source section (its heading
included; case, whitespace, quote styles and Markdown markup are ignored):
  exact substring (after normalisation)             -> VERIFIED
  best sliding window similarity >= 0.90            -> VERIFIED_FUZZY (matched span stored)
  otherwise                                          -> UNVERIFIED
"""
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Optional

FUZZY_THRESHOLD = 0.90

_QUOTE_CHARS = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"', "″": '"',
    "–": "-", "—": "-", "−": "-", " ": " ",
})


# Markdown that a quote may legitimately drop: list markers and heading hashes at line starts, emphasis and code.
_MD_LINE_MARKERS = re.compile(r"(?m)^[ \t]*(?:[-*+•]|\d+[.)]|#{1,6})[ \t]+")
_MD_INLINE = re.compile(r"\*\*|__|`")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").translate(_QUOTE_CHARS)
    text = _MD_INLINE.sub("", _MD_LINE_MARKERS.sub("", text)).lower()
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip(" .,;:!?\"'()[]-*•")


@dataclass(frozen=True)
class QuoteCheck:
    verification: str          # VERIFIED | VERIFIED_FUZZY | UNVERIFIED
    ratio: float               # 1.0 for exact
    matched_span: Optional[str]


def verify_quote(quote: str, source: str) -> QuoteCheck:
    q = normalize(quote)
    s = normalize(source)
    if not q or len(q) < 8:
        return QuoteCheck("UNVERIFIED", 0.0, None)
    if q in s:
        return QuoteCheck("VERIFIED", 1.0, quote.strip())

    # Slide a window of the quote's length (±20%) over the source, stepping by words.
    words = s.split(" ")
    q_tokens = q.split(" ")
    q_words = len(q_tokens)
    q_set = set(q_tokens)
    best_ratio, best_span = 0.0, None
    lengths = sorted({max(1, int(q_words * f)) for f in (0.8, 0.9, 1.0, 1.1, 1.2)})
    quick = SequenceMatcher(None, q, autojunk=False)
    for n in lengths:
        for start in range(0, max(1, len(words) - n + 1)):
            window_words = words[start:start + n]
            # Cheap prefilter: a >=90% character match needs most of the quote's words in the window.
            if len(q_set.intersection(window_words)) < 0.6 * len(q_set):
                continue
            window = " ".join(window_words)
            quick.set_seq2(window)
            if quick.real_quick_ratio() < best_ratio or quick.quick_ratio() < best_ratio:
                continue
            ratio = quick.ratio()
            if ratio > best_ratio:
                best_ratio, best_span = ratio, window
    if best_ratio >= FUZZY_THRESHOLD:
        return QuoteCheck("VERIFIED_FUZZY", round(best_ratio, 3), best_span)
    return QuoteCheck("UNVERIFIED", round(best_ratio, 3), None)
