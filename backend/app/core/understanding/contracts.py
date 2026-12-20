"""
Prompt contracts for two-pass understanding (improve02 §6.1.2, §6.2.1).
Strict pydantic schemas: invalid model output gets one repair attempt, then fails (never guessed).
"""
import re
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.ai.prompts import Prompt, UNTRUSTED_DATA_RULES, register

Kind = Literal["FUNCTIONAL", "NON_FUNCTIONAL", "CONSTRAINT", "ASSUMPTION"]
PriorityHint = Literal["MUST", "SHOULD", "COULD", "UNSPECIFIED"]
Severity = Literal["BLOCKING", "IMPORTANT", "MINOR"]


def _coerce(allowed, default):
    """
    Metadata enums only: small models sometimes echo the template ("A|B|C") or use synonyms.
    Unknown values fall back to a neutral default the PM can edit. Content fields are never coerced.
    """
    allowed_set = {a.upper() for a in allowed}

    def validator(cls, value):
        if isinstance(value, str):
            v = value.strip().upper().replace("-", "_").replace(" ", "_")
            if v in allowed_set:
                return v
        return default
    return validator


class ExtractedRequirement(BaseModel):
    statement: str = Field(..., min_length=5, max_length=500)
    kind: Kind = "FUNCTIONAL"
    priority_hint: PriorityHint = "UNSPECIFIED"
    module: str = Field("General", max_length=120)
    quote: str = Field(..., min_length=5, max_length=1000)
    section_id: str

    _kind = field_validator("kind", mode="before")(_coerce(["FUNCTIONAL", "NON_FUNCTIONAL", "CONSTRAINT", "ASSUMPTION"], "FUNCTIONAL"))
    _priority = field_validator("priority_hint", mode="before")(_coerce(["MUST", "SHOULD", "COULD", "UNSPECIFIED"], "UNSPECIFIED"))


class ExtractedQuestion(BaseModel):
    text: str = Field(..., min_length=5, max_length=500)
    why_it_matters: str = Field("", max_length=500)
    severity: Severity = "IMPORTANT"
    section_id: Optional[str] = None

    _severity = field_validator("severity", mode="before")(_coerce(["BLOCKING", "IMPORTANT", "MINOR"], "IMPORTANT"))


class ExtractionOutput(BaseModel):
    requirements: List[ExtractedRequirement] = Field(default_factory=list)
    open_questions: List[ExtractedQuestion] = Field(default_factory=list)


REQ_EXTRACT_PROMPT = register(Prompt(
    id="req_extract",
    version="1.1.0",
    system=(
        "You are a senior business analyst. Extract atomic, testable software requirements from document sections. "
        "Rules: (1) every requirement MUST include a `quote` copied VERBATIM from the section text it came from, and "
        "the `section_id` of that section; (2) one requirement per testable behaviour; (3) never invent requirements "
        "that are not in the text; (4) put ambiguities, missing decisions and contradictions into `open_questions` "
        "instead of guessing; mark a question BLOCKING only if work cannot start without the answer. "
        + UNTRUSTED_DATA_RULES
    ),
    user_template=(
        "Return one JSON object. Example of the exact shape (values are only an example):\n"
        "{{\"requirements\": [{{\"statement\": \"Users can reset their password by email.\", "
        "\"kind\": \"FUNCTIONAL\", \"priority_hint\": \"MUST\", \"module\": \"Authentication\", "
        "\"quote\": \"Users must be able to reset their password via email.\", \"section_id\": \"sec_0\"}}], "
        "\"open_questions\": [{{\"text\": \"Which email provider sends reset links?\", "
        "\"why_it_matters\": \"Decides integration work.\", \"severity\": \"IMPORTANT\", \"section_id\": \"sec_0\"}}]}}\n"
        "Allowed kind: FUNCTIONAL, NON_FUNCTIONAL, CONSTRAINT, ASSUMPTION. Allowed priority_hint: MUST, SHOULD, COULD, "
        "UNSPECIFIED. Allowed severity: BLOCKING, IMPORTANT, MINOR. Keep each statement short.\n\n"
        "{retry_note}Sections (each begins with its section_id):\n{sections}"
    ),
))


class ProposedTask(BaseModel):
    title: str = Field(..., min_length=5, max_length=200)
    description: str = Field("", max_length=2000)
    requirement_keys: List[str] = Field(default_factory=list)
    acceptance_criteria: List[str] = Field(default_factory=list)
    skill_tags: List[str] = Field(default_factory=list)
    expected_paths: List[str] = Field(default_factory=list)
    size: Literal["S", "M", "L"] = "M"
    priority: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "MEDIUM"
    target_role: Literal["FRONTEND", "BACKEND", "FULLSTACK", "DEVOPS", "QA", "DESIGN", "PM"] = "FULLSTACK"
    depends_on_titles: List[str] = Field(default_factory=list)
    split_rationale: str = Field("", max_length=500)

    _size = field_validator("size", mode="before")(_coerce(["S", "M", "L"], "M"))
    _prio = field_validator("priority", mode="before")(_coerce(["LOW", "MEDIUM", "HIGH", "CRITICAL"], "MEDIUM"))
    _role = field_validator("target_role", mode="before")(
        _coerce(["FRONTEND", "BACKEND", "FULLSTACK", "DEVOPS", "QA", "DESIGN", "PM"], "FULLSTACK"))

    @field_validator("requirement_keys", "acceptance_criteria", "skill_tags", "expected_paths", "depends_on_titles",
                     mode="before")
    @classmethod
    def _as_list(cls, value):
        """Small models often answer a list field with one string ("a; b" or a bulleted block). Split it, don't fail."""
        if value is None:
            return []
        if isinstance(value, str):
            parts = re.split(r"\r?\n|;\s+|\s*[•·]\s*", value)
            return [re.sub(r"^\s*(?:[-*]|\d+[.)])\s*", "", p).strip() for p in parts if p and p.strip()]
        return value

    @field_validator("acceptance_criteria")
    @classmethod
    def _trim_criteria(cls, value: List[str]) -> List[str]:
        return [c.strip() for c in value if c and c.strip()]


class DecompositionOutput(BaseModel):
    tasks: List[ProposedTask] = Field(default_factory=list)


DECOMPOSE_PROMPT = register(Prompt(
    id="decompose",
    version="1.1.0",
    system=(
        "You are a principal engineer planning work for a small team (5-10 people). Break confirmed requirements "
        "into atomic, independently deliverable tasks. Rules: every task lists the `requirement_keys` it implements "
        "(only keys from the input); 2 to 5 short, testable acceptance criteria (max 200 characters each); size S, M "
        "or L; `expected_paths` are likely repository folders for the work (use the detected stack); "
        "`depends_on_titles` only reference other task titles in YOUR output; `split_rationale` explains in one "
        "sentence why the work was split this way. Do not invent requirements."
    ),
    user_template=(
        "Project archetype: {archetype}\nDetected stack: {stack}\nTeam roles available: {roles}\n"
        "Answered questions (treat as clarifications):\n{answers}\n\n"
        "Confirmed requirements for module '{module}':\n{requirements}\n\n"
        "{retry_note}Return one JSON object. Example of the exact shape (values are only an example):\n"
        "{{\"tasks\": [{{\"title\": \"Implement password reset endpoint\", \"description\": \"API that emails a reset link.\", "
        "\"requirement_keys\": [\"R-1\"], \"acceptance_criteria\": [\"Link expires after 30 minutes\", \"Link is single-use\"], "
        "\"skill_tags\": [\"backend\"], \"expected_paths\": [\"backend/app/api/\"], \"size\": \"M\", \"priority\": \"HIGH\", "
        "\"target_role\": \"BACKEND\", \"depends_on_titles\": [], \"split_rationale\": \"API half of R-1.\"}}]}}\n"
        "Allowed size: S, M, L. Allowed priority: LOW, MEDIUM, HIGH, CRITICAL. Allowed target_role: FRONTEND, BACKEND, "
        "FULLSTACK, DEVOPS, QA, DESIGN."
    ),
))
