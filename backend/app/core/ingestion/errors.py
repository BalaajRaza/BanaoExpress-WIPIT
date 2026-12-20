"""
Rejection codes and the exact user-facing copy (improve02 §5.3).
"""
from typing import Any, Dict, List, Optional

LIMITS = {
    "max_bytes": 20 * 1024 * 1024,
    "max_pages": 200,
    "max_chars": 400_000,
    "min_words": 80,
}

SUPPORTED = "PDF, Word (.docx), Markdown or plain text"


class IngestionRejected(Exception):
    def __init__(self, code: str, detail: Optional[Dict[str, Any]] = None):
        self.code = code
        self.detail = detail or {}
        super().__init__(f"{code}: {self.detail}")

    @property
    def message(self) -> str:
        return rejection_message(self.code, self.detail)

    @property
    def actions(self) -> List[str]:
        return REJECTION_ACTIONS.get(self.code, ["UPLOAD_ANOTHER"])


def _human_size(n: int) -> str:
    return f"{n / (1024 * 1024):.1f} MB" if n >= 1024 * 1024 else f"{max(1, n // 1024)} KB"


def rejection_message(code: str, d: Dict[str, Any]) -> str:
    detected = d.get("detected", "this")
    if code == "UNSUPPORTED_TYPE":
        if d.get("kind") == "image":
            return (f"This looks like an image ({detected}). WIPIT reads requirements from text documents: "
                    f"{SUPPORTED}.")
        return f"WIPIT can't read {detected} files. Supported: PDF, DOCX, MD, TXT."
    if code == "SCANNED_PDF":
        return ("This PDF appears to be scanned images with no text layer, so WIPIT can't read it. "
                "Export it with text (or run OCR) and upload again.")
    if code == "GARBLED_TEXT":
        return ("The file's content doesn't look like readable text. It may be a binary file with a text "
                "extension.")
    if code == "UNREADABLE":
        return f"WIPIT couldn't read this file: {d.get('reason', 'it appears to be damaged')}."
    if code == "TOO_SHORT":
        return (f"Only {d.get('words', 0)} words found. For a short description, use 'Describe your project' "
                "instead; it's designed for that.")
    if code == "EMPTY":
        return "The file is empty."
    if code in ("TOO_LARGE", "TOO_LONG"):
        size = d.get("pages") and f"{d['pages']} pages" or d.get("bytes") and _human_size(d["bytes"]) or \
            f"{d.get('chars', 0):,} characters"
        return (f"This document is {size}. WIPIT supports up to 20 MB / 200 pages per document. Split it into "
                "parts (e.g. per module) and upload them together.")
    return "WIPIT couldn't use this file."


REJECTION_ACTIONS = {
    "UNSUPPORTED_TYPE": ["UPLOAD_ANOTHER", "PASTE_TEXT"],
    "SCANNED_PDF": ["UPLOAD_ANOTHER"],
    "GARBLED_TEXT": ["UPLOAD_ANOTHER"],
    "UNREADABLE": ["UPLOAD_ANOTHER", "PASTE_TEXT"],
    "TOO_SHORT": ["DESCRIBE_PROJECT"],
    "EMPTY": ["UPLOAD_ANOTHER", "PASTE_TEXT"],
    "TOO_LARGE": ["UPLOAD_MULTIPLE"],
    "TOO_LONG": ["UPLOAD_MULTIPLE"],
}
