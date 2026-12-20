"""
Deterministic fallbacks when no AI model is available (labelled engine=HEURISTIC everywhere).

Unlike the old heuristic PRD parser, these never invent text: extracted requirements are actual text from the
document (so their quotes verify by construction), and fallback tasks map 1:1 to requirements.

Two sources of requirements, in order:
  1. Structure the document already has. PRDs are often written as labelled fields per item, e.g.
       #### Task 1.1: Implement user authentication
       * **Priority:** CRITICAL
       * **Description:** Implement authentication endpoints ...
       * **Acceptance Criteria:**
         - Securely hash passwords ...
     or a non-functional list (* **Performance:** ingestion within 1.5s). These are read field by field.
  2. Requirement-language sentences (shall / must / should / users can ...) anywhere else.
"""
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from app.core.understanding.contracts import ExtractedRequirement, ProposedTask

_REQ_SENTENCE = re.compile(
    r"\b(shall|must|should|needs? to|is required to|will be able to|can|as an? [a-z ]{2,30}, i want)\b",
    re.IGNORECASE,
)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_BULLET = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s+")
_PRIORITY = [("MUST", re.compile(r"\b(shall|must|is required to)\b", re.I)),
             ("SHOULD", re.compile(r"\bshould\b", re.I)),
             ("COULD", re.compile(r"\b(could|may|nice to have)\b", re.I))]
_NFR = re.compile(r"\b(latency|performance|seconds?|milliseconds?|uptime|availability|secure|encrypt|scal|throughput|"
                  r"accessib|gdpr|compliance|p9\d)\b", re.I)

# "* **Label:** value", "**Label:** value" or "- Label: value" (a short label, then a colon).
_LABEL_LINE = re.compile(
    r"^\s*(?:[-*+•]\s+)?(?:\*\*|__)(?P<l1>[^*_:\n]{2,40}):\s*(?:\*\*|__)\s*(?P<v1>.*)$"
    r"|^\s*[-*+•]\s+(?P<l2>[A-Z][A-Za-z /&-]{1,30}):\s+(?P<v2>.+)$"
)
_CRITERIA_LABELS = {"acceptance criteria", "criteria", "definition of done", "requirements", "success criteria",
                    "conditions of satisfaction"}
_DESCRIPTION_LABELS = {"description", "summary", "requirement", "user story", "story", "goal", "objective"}
_NFR_LABELS = {"performance", "reliability", "security", "scalability", "availability", "usability",
               "accessibility", "compliance", "privacy", "latency", "maintainability", "observability",
               "portability", "resilience", "durability"}
_ROLE_LABELS = {"target role", "role", "owner role", "owner", "team", "assignee role", "discipline"}
_TASK_PRIORITY = {"CRITICAL": "CRITICAL", "BLOCKER": "CRITICAL", "P0": "CRITICAL", "HIGH": "HIGH", "P1": "HIGH",
                  "MUST": "HIGH", "MEDIUM": "MEDIUM", "P2": "MEDIUM", "SHOULD": "MEDIUM", "NORMAL": "MEDIUM",
                  "LOW": "LOW", "P3": "LOW", "COULD": "LOW", "MINOR": "LOW"}
_HINT_FROM_TASK_PRIORITY = {"CRITICAL": "MUST", "HIGH": "MUST", "MEDIUM": "SHOULD", "LOW": "COULD"}
_ROLES = {"FRONTEND", "BACKEND", "FULLSTACK", "DEVOPS", "QA", "DESIGN", "PM"}
_ROLE_ALIASES = {"FULL-STACK": "FULLSTACK", "FULL STACK": "FULLSTACK", "SRE": "DEVOPS", "INFRA": "DEVOPS",
                 "INFRASTRUCTURE": "DEVOPS", "UI": "FRONTEND", "UX": "DESIGN", "TEST": "QA", "TESTING": "QA",
                 "PRODUCT": "PM"}
# "Task 1.1: Title", "US-12 - Title", "Feature 3: Title" -> "Title"
_HEADING_PREFIX = re.compile(r"^\s*(?:(?:task|story|user story|feature|epic|item|req(?:uirement)?|us|fr|nfr)\s*)?"
                             r"[#A-Z]*-?\d+(?:\.\d+)*\s*[:\-–—.)]\s+", re.I)


@dataclass
class SectionStructure:
    fields: Dict[str, str] = field(default_factory=dict)        # label (lowercase) -> value text, verbatim
    criteria: List[str] = field(default_factory=list)           # bullet items under a criteria label, verbatim
    nfrs: List[Tuple[str, str]] = field(default_factory=list)   # (label, value) for non-functional labels

    @property
    def description(self) -> Optional[str]:
        return next((self.fields[k] for k in self.fields if k in _DESCRIPTION_LABELS and self.fields[k]), None)

    def value(self, labels) -> Optional[str]:
        return next((self.fields[k] for k in self.fields if k in labels and self.fields[k]), None)


def parse_structure(text: str) -> SectionStructure:
    """Read labelled fields and criteria lists. Values are kept exactly as written (minus list markers)."""
    out = SectionStructure()
    collecting = False
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        m = _LABEL_LINE.match(line)
        if m:
            label = (m.group("l1") or m.group("l2") or "").strip().lower()
            value = (m.group("v1") if m.group("l1") else m.group("v2") or "").strip()
            collecting = label in _CRITERIA_LABELS and not value
            if label in _NFR_LABELS and value:
                out.nfrs.append((label, value))
            elif value:
                out.fields.setdefault(label, value)
            continue
        if collecting and _BULLET.match(line):
            item = _BULLET.sub("", line).strip()
            if len(item) >= 5:
                out.criteria.append(item)
            continue
        if collecting and not line.startswith((" ", "\t")):
            collecting = False
    return out


def _priority_hint(structure: SectionStructure, text: str) -> str:
    raw = (structure.value({"priority"}) or "").strip().upper()
    task_priority = _TASK_PRIORITY.get(raw.split()[0] if raw else "")
    if task_priority:
        return _HINT_FROM_TASK_PRIORITY[task_priority]
    return next((p for p, rx in _PRIORITY if rx.search(text)), "UNSPECIFIED")


def _requirement(statement: str, quote: str, section_id: str, heading: str, priority: str,
                 kind: Optional[str] = None) -> ExtractedRequirement:
    return ExtractedRequirement(
        statement=statement.rstrip(".") + ".",
        kind=kind or ("NON_FUNCTIONAL" if _NFR.search(statement) else "FUNCTIONAL"),
        priority_hint=priority,
        module=(heading or "General")[:120],
        quote=quote[:1000],
        section_id=section_id,
    )


def extract_requirement_sentences(sections: List[Tuple[str, str, str]]) -> List[ExtractedRequirement]:
    """sections: [(section_id, heading, text)] -> requirements taken verbatim from the document."""
    out: List[ExtractedRequirement] = []
    for section_id, heading, text in sections:
        structure = parse_structure(text)
        used: List[str] = []
        priority = _priority_hint(structure, text)

        # 1. Structured items: the description is the requirement; criteria belong to it (used in Pass B).
        description = structure.description
        if description and len(description) >= 10:
            title = _HEADING_PREFIX.sub("", heading or "").strip()
            statement = f"{title}: {description}" if title and title.lower() not in description.lower() else description
            out.append(_requirement(statement[:500], description, section_id, heading, priority))
            used.append(description)
            used += structure.criteria
        elif structure.criteria:
            for item in structure.criteria:
                out.append(_requirement(item[:500], item, section_id, heading, priority))
                used.append(item)
        for label, value in structure.nfrs:
            out.append(_requirement(f"{label.title()}: {value}"[:500], value, section_id, heading,
                                    "MUST" if _PRIORITY[0][1].search(value) else "SHOULD", kind="NON_FUNCTIONAL"))
            used.append(value)

        # 2. Requirement-language sentences not already covered above. Labelled lines are skipped: they are
        #    metadata (Priority, Owner...) or were read as structure.
        used_norm = [u.lower() for u in used]
        for raw in _SENTENCE_SPLIT.split(text):
            if _LABEL_LINE.match(raw):
                continue
            sentence = _BULLET.sub("", raw).strip().strip("*").strip()
            if len(sentence) < 20 or len(sentence) > 400 or not _REQ_SENTENCE.search(sentence):
                continue
            low = sentence.lower()
            if any(low in u or u in low for u in used_norm):
                continue
            out.append(_requirement(sentence, sentence, section_id, heading,
                                    next((p for p, rx in _PRIORITY if rx.search(sentence)), "UNSPECIFIED")))
    return out


def _role_from(structure: SectionStructure) -> Optional[str]:
    raw = (structure.value(_ROLE_LABELS) or "").strip().upper()
    if not raw:
        return None
    first = re.split(r"[,/;(]| and ", raw)[0].strip()
    role = _ROLE_ALIASES.get(first, first.replace(" ", ""))
    return role if role in _ROLES else None


def tasks_from_requirements(requirements, sections: Optional[Dict[str, Tuple[str, str]]] = None) -> List[ProposedTask]:
    """One task per requirement. When the requirement's section is a structured item (title, description,
    acceptance criteria, role, priority), the task uses that structure instead of the bare statement.
    sections: section_id -> (heading, text)."""
    tasks: List[ProposedTask] = []
    for req in requirements:
        heading, text = (sections or {}).get(getattr(req, "section_id", None) or "", ("", ""))
        structure = parse_structure(text) if text else SectionStructure()
        structured = bool(structure.description) and (req.quote or "").strip() == structure.description.strip()

        if structured:
            title = _HEADING_PREFIX.sub("", heading or "").strip() or structure.description
            criteria = structure.criteria or [req.statement[:200]]
            raw_priority = (structure.value({"priority"}) or "").strip().upper()
            priority = _TASK_PRIORITY.get(raw_priority.split()[0] if raw_priority else "",
                                          "HIGH" if req.priority_hint == "MUST" else "MEDIUM")
            tasks.append(ProposedTask(
                title=title[:120] if len(title) >= 5 else f"Implement {req.key}",
                description=structure.description,
                requirement_keys=[req.key],
                acceptance_criteria=criteria,
                size="L" if len(criteria) > 5 else "M",
                priority=priority,
                target_role=_role_from(structure) or "FULLSTACK",
                split_rationale="Planned without an AI model, from the document's own task structure.",
            ))
            continue

        title = re.sub(r"^(the system|users?|the user|it)\s+(shall|must|should|can|will)\s+(be able to\s+)?", "",
                       req.statement, flags=re.I).strip().rstrip(".")
        title = (title[:1].upper() + title[1:])[:120] if title else req.statement[:120]
        tasks.append(ProposedTask(
            title=title if len(title) >= 5 else f"Implement {req.key}",
            description=req.statement,
            requirement_keys=[req.key],
            acceptance_criteria=[req.statement[:200]],
            size="M",
            priority="HIGH" if req.priority_hint == "MUST" else "MEDIUM",
            split_rationale="Fallback: one task per requirement (no AI model available).",
        ))
    return tasks
