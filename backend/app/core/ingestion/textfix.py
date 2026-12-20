"""
Clean-up of text pulled out of PDFs, before sectioning (docs/plan_planning_v2.md §6).

PDF extractors return text in layout order with artefacts that confuse both the sectioner and the model:
bullet glyphs from symbol fonts, words split at line-end hyphens, numbered headings split from their title,
table-of-contents lines with dot leaders, and bare page numbers. Pure functions, no I/O.
"""
import re

_BULLET_CHARS = "•∙●▪◦‣⁃�·■–"
_BULLET_LINE = re.compile(rf"^\s*[{_BULLET_CHARS}]\s*")
_HYPHEN_BREAK = re.compile(r"([A-Za-z]{2,})-\n([a-z]{2,})")
_NUMBER_ONLY = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s*$")
_DOT_LEADER = re.compile(r"(?:\.\s?){4,}\s*\d*\s*$")
_PAGE_NUMBER = re.compile(r"^\s*\d{1,3}\s*$")


def clean_pdf_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace(" ", " ")
    text = _HYPHEN_BREAK.sub(r"\1\2", text)

    lines = text.split("\n")
    out = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        # "7.1" on its own line followed by "Performance & Latency" -> "7.1 Performance & Latency"
        m = _NUMBER_ONLY.match(line)
        if m and i + 1 < len(lines):
            nxt = lines[i + 1].strip()
            if nxt and nxt[0].isupper() and len(nxt) <= 90 and not _NUMBER_ONLY.match(nxt):
                line = f"{m.group(1)} {nxt}"
                i += 1
        i += 1
        if _DOT_LEADER.search(line):
            continue  # table-of-contents entry
        if _PAGE_NUMBER.match(line):
            continue  # bare page number (numbered headings were joined above)
        if _BULLET_LINE.match(line):
            line = _BULLET_LINE.sub("• ", line)
        out.append(line)
    return "\n".join(out).strip()
