"""
Text extraction per real type (improve02 §5.2 step 3). The old `latin-1, errors="replace"` fallback is gone:
text that is not valid UTF-8/UTF-16 is rejected instead of being turned into garbage.
"""
import io
from dataclasses import dataclass, field
from typing import List, Optional

from app.core.ingestion.errors import IngestionRejected


@dataclass
class ExtractedPage:
    number: int
    text: str


@dataclass
class Extracted:
    pages: List[ExtractedPage]
    # Lightweight structure hints for sectioning: (page, heading_level, heading_text) found by the extractor.
    headings: List[tuple] = field(default_factory=list)
    page_count: Optional[int] = None

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.pages if p.text)


def extract_pdf(data: bytes) -> Extracted:
    """PyMuPDF first (keeps word spacing in LaTeX/bold runs that pypdf drops), pypdf as the fallback."""
    from app.core.ingestion.textfix import clean_pdf_text

    try:
        import pymupdf  # type: ignore
    except ImportError:
        pymupdf = None
    if pymupdf is not None:
        try:
            doc = pymupdf.open(stream=data, filetype="pdf")
            if doc.needs_pass and not doc.authenticate(""):
                raise IngestionRejected("UNREADABLE", {"reason": "password-protected PDF"})
            pages = [ExtractedPage(i, clean_pdf_text(page.get_text("text", sort=False, clip=pymupdf.INFINITE_RECT()) or ""))
                     for i, page in enumerate(doc, start=1)]
            count = doc.page_count
            doc.close()
            if any(p.text for p in pages):
                return Extracted(pages=pages, page_count=count)
        except IngestionRejected:
            raise
        except Exception:
            pass  # fall through to pypdf

    extracted = _extract_pdf_pypdf(data)
    for page in extracted.pages:
        page.text = clean_pdf_text(page.text)
    return extracted


def _extract_pdf_pypdf(data: bytes) -> Extracted:
    try:
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:
                raise IngestionRejected("UNREADABLE", {"reason": "password-protected PDF"})
        pages = []
        for i, page in enumerate(reader.pages, start=1):
            try:
                pages.append(ExtractedPage(i, (page.extract_text() or "").strip()))
            except Exception:
                pages.append(ExtractedPage(i, ""))
        return Extracted(pages=pages, page_count=len(reader.pages))
    except IngestionRejected:
        raise
    except Exception as e:
        raise IngestionRejected("UNREADABLE", {"reason": f"PDF could not be parsed ({type(e).__name__})"})


def extract_docx(data: bytes) -> Extracted:
    try:
        import docx  # python-docx
    except ImportError:  # pragma: no cover - declared dependency
        raise IngestionRejected("UNSUPPORTED_TYPE", {"detected": "Word document (python-docx not installed)"})
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as e:
        raise IngestionRejected("UNREADABLE", {"reason": f"Word document could not be parsed ({type(e).__name__})"})

    lines: List[str] = []
    headings = []
    body = document.element.body
    # Walk paragraphs and tables in document order.
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            para = docx.text.paragraph.Paragraph(child, document)
            text = para.text.strip()
            if not text:
                continue
            style = (para.style.name if para.style is not None else "") or ""
            if style.lower().startswith("heading") or style.lower() == "title":
                level = 1
                digits = "".join(ch for ch in style if ch.isdigit())
                if digits:
                    level = max(1, min(6, int(digits)))
                lines.append(f"{'#' * level} {text}")
                headings.append((1, level, text))
            else:
                lines.append(text)
        elif tag == "tbl":
            table = docx.table.Table(child, document)
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    lines.append(" | ".join(cells))
    return Extracted(pages=[ExtractedPage(1, "\n".join(lines))], headings=headings, page_count=None)


def decode_text(data: bytes) -> Extracted:
    if data.startswith(b"\xef\xbb\xbf"):
        candidates = ["utf-8-sig"]
    elif data.startswith((b"\xff\xfe", b"\xfe\xff")):
        candidates = ["utf-16"]
    else:
        candidates = ["utf-8"]
    for encoding in candidates:
        try:
            text = data.decode(encoding)
            return Extracted(pages=[ExtractedPage(1, text.replace("\r\n", "\n"))])
        except UnicodeDecodeError:
            continue
    raise IngestionRejected("GARBLED_TEXT", {"reason": "not valid UTF-8/UTF-16 text"})
