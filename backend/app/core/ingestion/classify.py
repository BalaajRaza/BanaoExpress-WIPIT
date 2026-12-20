"""
Document classification (improve02 §5.5): REQUIREMENTS | PARTIAL | NOT_A_SPEC (+ closest category).

Heuristic signals (deterministic) and a model verdict are combined:
  both agree        -> that class
  they disagree     -> NEEDS_CONFIRMATION (both signals shown to the PM), except:
    - rules say UNKNOWN and the model says REQUIREMENTS/PARTIAL -> the model decides
    - rules clearly say REQUIREMENTS and the model only says "not a spec" without naming a concrete
      non-spec kind (invoice, resume, ...) -> the rules decide. Small local models often call technical
      PRDs and architecture specs "other"; a named category is a real signal, a generic one is not.
  model unavailable -> heuristic alone (engine=HEURISTIC), NEEDS_CONFIRMATION when it is not decisive
"""
import random
import re
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from app.core.ai.prompts import Prompt, UNTRUSTED_DATA_RULES, register, wrap_untrusted
from app.core.ingestion.sectioning import Section

_REQ_PATTERNS = [
    r"\bshall\b", r"\bmust\b", r"\bshould\b", r"\bthe system\b", r"\bas an? [a-z ]{2,30}, i want\b",
    r"\busers? (can|should|must|will be able to)\b", r"\bacceptance criteria\b", r"\bgiven\b[^.\n]{0,80}\bwhen\b",
    r"\b(?:FR|NFR|REQ|US|R)-?\d+\b", r"\brequirements?\b", r"\bfeatures?\b", r"\bscope\b", r"\buser stor(y|ies)\b",
    r"\bendpoints?\b", r"\bnon-functional\b",
]
_NEGATIVE = {
    "invoice": [r"\binvoice\b", r"\b(sub)?total\b", r"\bamount due\b", r"\bbill to\b", r"\btax\b", r"\bpayment terms\b", r"\bqty\b"],
    "resume": [r"\bcurriculum vitae\b", r"\bwork experience\b", r"\beducation\b", r"\breferences available\b",
               r"\bprofessional summary\b", r"\bcertifications\b"],
    "meeting_notes": [r"\battendees\b", r"\baction items?\b", r"\bagenda\b", r"\bminutes\b", r"\bnext steps\b"],
    "article": [r"\b(he|she) said\b", r"\baccording to\b", r"\breporter\b", r"\bpublished\b", r"\bchapter\b"],
    "marketing": [r"\bsign up today\b", r"\blimited time\b", r"\bour customers\b", r"\bbest[- ]in[- ]class\b"],
}
_REQ_RX = [re.compile(p, re.IGNORECASE) for p in _REQ_PATTERNS]
_NEG_RX = {k: [re.compile(p, re.IGNORECASE) for p in v] for k, v in _NEGATIVE.items()}


@dataclass
class HeuristicVerdict:
    classification: str              # REQUIREMENTS | PARTIAL | NOT_A_SPEC | UNKNOWN
    category: str                    # requirements | meeting_notes | invoice | resume | article | marketing | other
    requirement_density: float       # matches per 1,000 words
    negative_scores: Dict[str, float]
    reasons: List[str] = field(default_factory=list)


def heuristic_classify(text: str, words: int) -> HeuristicVerdict:
    per_k = 1000.0 / max(words, 1)
    req_hits = sum(len(rx.findall(text)) for rx in _REQ_RX)
    density = req_hits * per_k
    neg = {k: sum(len(rx.findall(text)) for rx in rxs) * per_k for k, rxs in _NEG_RX.items()}
    top_neg, top_score = max(neg.items(), key=lambda kv: kv[1])

    reasons = [f"{req_hits} requirement-style phrases ({density:.1f} per 1,000 words)"]
    if top_score >= 3:
        reasons.append(f"{top_neg.replace('_', ' ')} markers ({top_score:.1f} per 1,000 words)")

    if density >= 8 and top_score < density / 2:
        return HeuristicVerdict("REQUIREMENTS", "requirements", density, neg, reasons)
    if top_neg == "meeting_notes" and top_score >= 3:
        return HeuristicVerdict("PARTIAL", "meeting_notes", density, neg, reasons)
    if top_score >= 4 and density < 6:
        return HeuristicVerdict("NOT_A_SPEC", top_neg, density, neg, reasons)
    if density < 2:
        return HeuristicVerdict("NOT_A_SPEC", "other", density, neg, reasons + ["almost no requirement language"])
    return HeuristicVerdict("UNKNOWN", "other", density, neg, reasons)


class ModelClassification(BaseModel):
    classification: Literal["REQUIREMENTS", "PARTIAL", "NOT_A_SPEC"]
    category: Literal["requirements", "meeting_notes", "invoice", "resume", "article", "marketing", "code", "other"]
    reasons: List[str] = Field(default_factory=list, max_length=3)


DOC_CLASSIFY_PROMPT = register(Prompt(
    id="doc_classify",
    version="1.2.0",
    system=(
        "You classify documents for a software project-planning tool. Decide whether the document describes "
        "software to build (REQUIREMENTS), is partially relevant material such as meeting notes or a brief "
        "(PARTIAL), or is not about building software at all (NOT_A_SPEC). PRDs, technical design documents, "
        "architecture specifications, API specifications, SLAs and user stories all count as REQUIREMENTS, even "
        "when they explain how the system works rather than listing numbered requirements. Use NOT_A_SPEC only "
        "for things like invoices, resumes, news articles, marketing copy or unrelated text. " + UNTRUSTED_DATA_RULES
    ),
    # Example-based: small models copy an "A|B|C" template literally instead of choosing one value.
    user_template=(
        "Classify the document excerpt below.\n"
        "classification is exactly one of: REQUIREMENTS, PARTIAL, NOT_A_SPEC.\n"
        "category is exactly one of: requirements, meeting_notes, invoice, resume, article, marketing, code, other.\n"
        "Reply with JSON only, shaped like this example:\n"
        "{{\"classification\": \"REQUIREMENTS\", \"category\": \"requirements\", "
        "\"reasons\": [\"Lists features the system must provide\"]}}\n\n{document}"
    ),
))


def classification_sample(sections: List[Section], limit: int = 4000, seed: Optional[int] = None) -> str:
    """First 2 sections + 2 random requirement sections, capped at `limit` characters (§5.5)."""
    if not sections:
        return ""
    chosen = list(sections[:2])
    rest = [s for s in sections[2:] if s.role == "REQUIREMENTS"]
    rng = random.Random(seed if seed is not None else len(sections))
    chosen += rng.sample(rest, k=min(2, len(rest)))
    parts, used = [], 0
    for s in chosen:
        block = f"## {s.heading}\n{s.text}" if s.heading else s.text
        take = block[: max(0, limit - used)]
        if not take:
            break
        parts.append(take)
        used += len(take)
    return "\n\n".join(parts)


# Model categories that do not name a concrete kind of non-spec document.
WEAK_MODEL_CATEGORIES = ("other", "requirements", "code")


def combine(heuristic: HeuristicVerdict, model: Optional[ModelClassification]) -> Dict[str, str]:
    """Return {'classification', 'status', 'category', 'agreement'} per the §5.5 combination rule."""
    if model is None:
        if heuristic.classification in ("REQUIREMENTS", "PARTIAL"):
            return {"classification": heuristic.classification, "status": "ACCEPTED",
                    "category": heuristic.category, "agreement": "heuristic_only"}
        return {"classification": heuristic.classification, "status": "NEEDS_CONFIRMATION",
                "category": heuristic.category, "agreement": "heuristic_only"}
    if model.classification == heuristic.classification:
        status = "NEEDS_CONFIRMATION" if model.classification == "NOT_A_SPEC" else "ACCEPTED"
        return {"classification": model.classification, "status": status, "category": model.category,
                "agreement": "agree"}
    # UNKNOWN heuristic defers to a non-negative model verdict.
    if heuristic.classification == "UNKNOWN" and model.classification in ("REQUIREMENTS", "PARTIAL"):
        return {"classification": model.classification, "status": "ACCEPTED", "category": model.category,
                "agreement": "model_decided"}
    # Strong requirement language beats a model verdict that names no concrete non-spec kind.
    if heuristic.classification == "REQUIREMENTS" and (
            model.classification == "PARTIAL" or model.category in WEAK_MODEL_CATEGORIES):
        return {"classification": "REQUIREMENTS", "status": "ACCEPTED", "category": "requirements",
                "agreement": "rules_decided"}
    return {"classification": model.classification, "status": "NEEDS_CONFIRMATION", "category": model.category,
            "agreement": "disagree"}
