"""
Plain-language checker for task and feature titles (docs/plan_planning_v2.md §2 step 4).

Titles describe what the team delivers, in words a PM or a new teammate understands. Implementation
details (routes, identifiers, file names, thresholds, protocol jargon) belong in the description or in the
feature's quality notes. Pure functions.
"""
import re
from typing import List

_CHECKS = [
    (re.compile(r"(^|\s)/[a-z0-9_{}\-]+(/|\b)", re.I), "contains a URL path"),
    (re.compile(r"\b[a-z]+_[a-z0-9_]+\b"), "contains a code identifier"),
    (re.compile(r"\b[a-z]+[A-Z][A-Za-z]*\(?\)?"), "contains a code identifier"),
    (re.compile(r"\b\w+\.(py|ts|tsx|js|dart|json|yaml|yml|sql|md|toml|env)\b", re.I), "contains a file name"),
    (re.compile(r"\b\d+(\.\d+)?\s?(ms|s|sec|kb|mb|gb|rps|qps|%)(?!\w)", re.I), "contains a numeric threshold"),
    (re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\b"), "contains an HTTP method"),
    (re.compile(r"\b(endpoint|payload|schema|middleware|webhook|cron|regex|orm|dto|jwt|ttft|ner|"
                r"embeddings?|vectors?|websockets?|asyncio|bytesio|crud|rbac|uuid|json)\b", re.I),
     "uses technical jargon"),
]


_ALLOWED = re.compile(r"\b(?:iOS|iPhone|iPad|iPadOS|macOS|watchOS|tvOS|eBay|iCloud)\b")


_TECH_NAME = re.compile(r"\b(?:[A-Z][a-z]+[A-Z][A-Za-z]*|[A-Z]{3,}[a-z]*)\b")   # LangGraph, ChromaDB, TTFT
_TECH_WORDS = re.compile(r"\b(vector|database|backend|frontend|api|orchestration|pipeline|docker|redis|"
                         r"websockets?|llm|model)\b", re.I)


def feature_name_problems(name: str) -> List[str]:
    """Feature names say what the product does; technology names belong in the feature's notes."""
    text = _ALLOWED.sub("Product", name or "")
    found = []
    if _TECH_NAME.search(text):
        found.append("names a technology")
    if len(_TECH_WORDS.findall(text)) >= 2:
        found.append("is described in technical terms")
    found += [p for p in title_problems(name) if p not in found]
    return found


def title_problems(title: str) -> List[str]:
    text = _ALLOWED.sub("Product", title or "")
    found: List[str] = []
    for rx, reason in _CHECKS:
        if rx.search(text) and reason not in found:
            found.append(reason)
    if len((title or "").split()) > 14:
        found.append("is too long")
    return found
