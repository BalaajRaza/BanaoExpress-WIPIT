"""
Diff hunks with stable ids (H1, H2, ...) so the commit judge can cite evidence that code can verify
(improve02 §8.1 step 3: a criterion whose cited hunk doesn't exist is downgraded to NOT_ADDRESSED).
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

_FILE = re.compile(r"^diff --git a/(.+?) b/(.+)$")
_HUNK = re.compile(r"^@@ [^@]+ @@")
_NEW_START = re.compile(r"\+(\d+)(?:,(\d+))?")


@dataclass
class Hunk:
    id: str
    file: str
    header: str
    lines: List[str] = field(default_factory=list)

    @property
    def new_range(self) -> Optional[List[int]]:
        m = _NEW_START.search(self.header)
        if not m:
            return None
        start = int(m.group(1))
        length = int(m.group(2) or 1)
        return [start, start + max(length - 1, 0)]

    def excerpt(self, max_lines: int = 15) -> str:
        changed = [l for l in self.lines if l.startswith(("+", "-")) and not l.startswith(("+++", "---"))]
        chosen = changed[:max_lines] or self.lines[:max_lines]
        more = len(changed) - len(chosen)
        return "\n".join(chosen) + (f"\n… {more} more changed lines" if more > 0 else "")


def parse_hunks(diff_text: str) -> List[Hunk]:
    hunks: List[Hunk] = []
    current_file: Optional[str] = None
    current: Optional[Hunk] = None
    for line in (diff_text or "").splitlines():
        m = _FILE.match(line)
        if m:
            current_file, current = m.group(2), None
            continue
        if _HUNK.match(line) and current_file:
            current = Hunk(id=f"H{len(hunks) + 1}", file=current_file, header=_HUNK.match(line).group(0))
            hunks.append(current)
            continue
        if current is not None:
            current.lines.append(line)
    return hunks


def render_for_prompt(hunks: List[Hunk], max_chars: int = 12000, max_lines_per_hunk: int = 40) -> str:
    out, used = [], 0
    for h in hunks:
        body = "\n".join(h.lines[:max_lines_per_hunk])
        block = f"[{h.id}] {h.file} {h.header}\n{body}"
        if used + len(block) > max_chars:
            out.append(f"… {len(hunks) - len(out)} more hunks omitted for length")
            break
        out.append(block)
        used += len(block)
    return "\n\n".join(out)


def index_hunks(hunks: List[Hunk]) -> Dict[str, Hunk]:
    """Look up by id ("H3"), by header, or by "file header"."""
    index: Dict[str, Hunk] = {}
    for h in hunks:
        index[h.id.lower()] = h
        index[h.header.lower()] = h
        index[f"{h.file} {h.header}".lower()] = h
    return index
