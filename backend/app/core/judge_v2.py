"""Per-criterion commit judge (improve02 §8.1, prompt `commit_judge` v2)."""
from typing import Dict, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from app.core.ai.prompts import Prompt, UNTRUSTED_DATA_RULES, register
from app.core.diff_hunks import Hunk, index_hunks


class Evidence(BaseModel):
    hunk: Optional[str] = None           # "H3" preferred; a header string is also accepted
    file: Optional[str] = None


class CriterionVerdict(BaseModel):
    criterion: str
    verdict: Literal["ADDRESSED", "PARTIAL", "NOT_ADDRESSED"]
    evidence: Optional[Evidence] = None


class JudgeV2Output(BaseModel):
    related: bool
    criteria: List[CriterionVerdict] = Field(default_factory=list)
    reasoning: str = Field("", max_length=600)


COMMIT_JUDGE_PROMPT = register(Prompt(
    id="commit_judge",
    version="2.0.0",
    system=(
        "You judge whether a code change makes progress on a software task, criterion by criterion. "
        "For EACH acceptance criterion return ADDRESSED (the diff implements it), PARTIAL (meaningful progress) or "
        "NOT_ADDRESSED, and cite the hunk id (e.g. \"H3\") that shows it. Never mark a criterion ADDRESSED without "
        "citing a hunk. Set `related` false if the change is about something else. Do not reward the change for "
        "being in the same general domain. " + UNTRUSTED_DATA_RULES
    ),
    user_template=(
        "Task: {title}\nDescription: {description}\nAcceptance criteria:\n{criteria}\n\n"
        "Commit message: {message}\nDiff hunks (cite by id):\n{hunks}\n\n"
        "Return JSON: {{\"related\": true|false, \"criteria\": [{{\"criterion\": \"<copy of the criterion>\", "
        "\"verdict\": \"ADDRESSED|PARTIAL|NOT_ADDRESSED\", \"evidence\": {{\"hunk\": \"H1\"}}}}], "
        "\"reasoning\": \"one or two sentences\"}}"
    ),
))


def verify_verdicts(output: JudgeV2Output, criteria: List[str], hunks: List[Hunk]) -> Tuple[List[str], List[Dict]]:
    """
    Align verdicts to the task's criteria (by position, falling back to text) and enforce evidence:
    ADDRESSED/PARTIAL without an existing hunk is downgraded to NOT_ADDRESSED.
    Returns (verdicts aligned to `criteria`, details list for receipts).
    """
    idx = index_hunks(hunks)
    by_text = {v.criterion.strip().lower(): v for v in output.criteria}
    aligned: List[str] = []
    details: List[Dict] = []
    for i, criterion in enumerate(criteria):
        v = by_text.get(criterion.strip().lower()) or (output.criteria[i] if i < len(output.criteria) else None)
        verdict, hunk, note = "NOT_ADDRESSED", None, None
        if v is not None:
            verdict = v.verdict
            ref = ((v.evidence.hunk if v.evidence else None) or "").strip().lower()
            hunk = idx.get(ref)
            if hunk is None and v.evidence and v.evidence.file:
                hunk = next((h for h in hunks if h.file == v.evidence.file), None)
            if verdict != "NOT_ADDRESSED" and hunk is None:
                verdict, note = "NOT_ADDRESSED", "downgraded: cited evidence not found in the diff"
        aligned.append(verdict)
        details.append({
            "criterion": criterion, "verdict": verdict, "note": note,
            "file": hunk.file if hunk else None, "hunk_header": hunk.header if hunk else None,
            "hunk_id": hunk.id if hunk else None,
        })
    return aligned, details
