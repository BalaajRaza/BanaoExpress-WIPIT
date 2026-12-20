"""
Prompt contracts for planning v2. Output schemas are lenient on length (text is clipped, never rejected) and
strict on shape; invalid JSON gets one repair attempt in the router, then the step fails visibly.
"""
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.ai.prompts import Prompt, UNTRUSTED_DATA_RULES, register


def _clip(limit: int):
    def validator(cls, value):
        if value is None:
            return ""
        value = str(value).strip()
        return value[:limit]
    return validator


def _clip_list(limit: int, items: int):
    def validator(cls, value):
        if not value:
            return []
        if isinstance(value, str):
            value = [value]
        out = []
        for v in value:
            if v is None:
                continue
            text = (v if isinstance(v, str) else str(v)).strip()
            if text:
                out.append(text[:limit])
        return out[:items]
    return validator


def _upper_choice(allowed, default):
    allowed_set = {a.upper() for a in allowed}

    def validator(cls, value):
        if isinstance(value, str):
            v = value.strip().upper().replace("-", "_").replace(" ", "_")
            if v in allowed_set:
                return v
        return default
    return validator


# ============================================================================ 1. understand

class BriefPart(BaseModel):
    name: str = ""
    description: str = ""

    _n = field_validator("name", mode="before")(_clip(120))
    _d = field_validator("description", mode="before")(_clip(600))


class BriefCapability(BriefPart):
    section_ids: List[str] = Field(default_factory=list)

    _s = field_validator("section_ids", mode="before")(_clip_list(40, 10))


class TimelinePhaseFact(BaseModel):
    name: str = ""
    goal: str = ""
    duration_weeks: Optional[float] = None
    duration_days: Optional[int] = None       # calendar days, only when the document says days
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    deliverables: List[str] = Field(default_factory=list)
    quote: str = ""

    _n = field_validator("name", mode="before")(_clip(120))
    _g = field_validator("goal", mode="before")(_clip(400))
    _d = field_validator("deliverables", mode="before")(_clip_list(300, 15))
    _q = field_validator("quote", mode="before")(_clip(400))


class TimelineFacts(BaseModel):
    start_date: Optional[str] = None
    deadline: Optional[str] = None
    total_duration_weeks: Optional[float] = None
    total_duration_days: Optional[int] = None
    phases: List[TimelinePhaseFact] = Field(default_factory=list)
    quote: str = ""

    _q = field_validator("quote", mode="before")(_clip(400))


class AnsweredQuestion(BaseModel):
    """An open question the PM answered on the Understand step; later steps plan with the answer."""
    question: str = ""
    answer: str = ""

    _q = field_validator("question", mode="before")(_clip(300))
    _a = field_validator("answer", mode="before")(_clip(1000))


class BriefOutput(BaseModel):
    product_name: str = ""
    summary: str = ""
    audience: List[str] = Field(default_factory=list)
    platforms: List[str] = Field(default_factory=list)
    components: List[BriefPart] = Field(default_factory=list)
    capabilities: List[BriefCapability] = Field(default_factory=list)
    constraints: List[str] = Field(default_factory=list)
    out_of_scope: List[str] = Field(default_factory=list)
    timeline: TimelineFacts = Field(default_factory=TimelineFacts)
    open_questions: List[str] = Field(default_factory=list)
    # Filled by the PM, not the model: kept through edits and re-reads of the brief.
    answered_questions: List[AnsweredQuestion] = Field(default_factory=list)

    _p = field_validator("product_name", mode="before")(_clip(120))
    _s = field_validator("summary", mode="before")(_clip(1500))
    _a = field_validator("audience", mode="before")(_clip_list(200, 12))
    _pl = field_validator("platforms", mode="before")(_clip_list(120, 10))
    _c = field_validator("constraints", mode="before")(_clip_list(300, 30))
    _o = field_validator("out_of_scope", mode="before")(_clip_list(300, 15))
    _q = field_validator("open_questions", mode="before")(_clip_list(300, 15))


_BRIEF_SHAPE = (
    'Return ONE JSON object with exactly these keys: {"product_name": str, "summary": str (3-5 plain sentences: '
    'what it is, who it is for, what it does), "audience": [str], "platforms": [str], "components": [{"name": str, '
    '"description": str}], "capabilities": [{"name": str, "description": str, "section_ids": [str]}], '
    '"constraints": [str], "out_of_scope": [str], "timeline": {"start_date": "YYYY-MM-DD"|null, "deadline": '
    '"YYYY-MM-DD"|null, "total_duration_weeks": number|null, "total_duration_days": number|null, "phases": '
    '[{"name": str, "goal": str, "duration_weeks": number|null, "duration_days": number|null, "start_date": '
    '"YYYY-MM-DD"|null, "end_date": "YYYY-MM-DD"|null, "deliverables": [str], "quote": str}], "quote": str}, '
    '"open_questions": [str]}.'
)

UNDERSTAND_PROMPT = register(Prompt(
    id="plan_understand",
    version="1.0.0",
    system=(
        "You are an experienced product manager reading a product document before planning the work. First "
        "understand the system as a whole. Write in plain language a new teammate understands. Rules: "
        "(1) `capabilities` are the things a user can do or experience (e.g. 'Remembers past conversations'), "
        "not technologies; list every capability the document describes, including ones only described in prose, "
        "tables or architecture sections; cite the section_ids they come from. "
        "(2) `components` are the main parts of the system in plain words. "
        "(3) `constraints` keep the technical rules (performance targets, privacy, security, chosen technologies). "
        "(4) `timeline`: copy ONLY dates, durations and phases/milestones the document states (e.g. 'Weeks 1-2' is "
        "duration_weeks 2); include a short verbatim `quote` for each; never invent dates. Use null when unknown. "
        "(5) `open_questions`: decisions the document leaves open that affect planning. "
        + _BRIEF_SHAPE + " " + UNTRUSTED_DATA_RULES
    ),
    user_template="{note}Document sections (each starts with its section_id):\n{sections}",
))

MERGE_BRIEF_PROMPT = register(Prompt(
    id="plan_understand_merge",
    version="1.0.0",
    system=(
        "You merge partial project briefs, each written from one part of the same document, into one brief. "
        "Combine duplicates, keep every distinct capability and constraint, keep all timeline facts with their "
        "quotes, and rewrite the summary for the whole product. " + _BRIEF_SHAPE
    ),
    user_template="Partial briefs (JSON):\n{parts}",
))


BRIEF_ANSWERS_PROMPT = register(Prompt(
    id="plan_brief_answers",
    version="1.0.0",
    system=(
        "You are a product manager updating a project brief after the PM answered questions the product document "
        "left open. Apply each answer to the brief: change only what the answer affects (summary, capabilities, "
        "components, constraints, out_of_scope, audience, platforms). Examples: an answer that adds something to "
        "build becomes or changes a capability; an answer that rules something out goes to out_of_scope; a "
        "technical decision goes to constraints. Keep everything the answers don't touch exactly as it is, including "
        "section_ids. Never invent facts beyond the answers. Keep the summary 3-5 plain sentences. "
        "Return the full updated brief. " + _BRIEF_SHAPE + " " + UNTRUSTED_DATA_RULES
    ),
    user_template="Current brief (JSON):\n{brief}\n\nThe PM's answers:\n{answers}",
))


class PhaseAdviceItem(BaseModel):
    name: str = ""
    goal: str = ""
    share_percent: float = 0.0   # share of the working days, before WIPit fits them to the calendar
    reason: str = ""

    _n = field_validator("name", mode="before")(_clip(120))
    _g = field_validator("goal", mode="before")(_clip(400))
    _r = field_validator("reason", mode="before")(_clip(300))

    @field_validator("share_percent", mode="before")
    @classmethod
    def _share(cls, value):
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return 0.0


class PhaseAdviceOutput(BaseModel):
    phases: List[PhaseAdviceItem] = Field(default_factory=list)
    advice: str = ""

    _a = field_validator("advice", mode="before")(_clip(600))


PHASE_ADVICE_PROMPT = register(Prompt(
    id="plan_phase_advice",
    version="1.0.0",
    system=(
        "You are an experienced delivery lead advising a PM how to split the time they have across project phases. "
        "You are given the product brief, the number of working days available, the team, and the phases (if any). "
        "If phases are given, keep EXACTLY those names in the same order. If none are given, propose 3-5 phases in "
        "build order (foundations, core experience, secondary features, testing and launch), fewer for short "
        "projects. For each phase give `share_percent`: the share of the working time it should get (all shares add "
        "up to 100), based on how much of the product's work belongs to it; and a one-sentence `reason` a PM finds "
        "useful. Building the core product usually takes the largest share; set-up and launch phases are short; "
        "leave real time for testing. `advice`: 1-2 plain sentences of overall advice for this timeline (e.g. what "
        "to cut first if it runs late). Do not give day counts; WIPit turns the shares into working days. "
        'Return ONE JSON object: {"phases": [{"name": str, "goal": str, "share_percent": number, "reason": str}], '
        '"advice": str}. ' + UNTRUSTED_DATA_RULES
    ),
    user_template=(
        "Product brief (JSON):\n{brief}\n\nWorking days available: {days}\nTeam roles: {roles}\n\n"
        "Phases:\n{phases}"
    ),
))


# ============================================================================ 2. phases & features

class PhaseOut(BaseModel):
    name: str
    goal: str = ""

    _n = field_validator("name", mode="before")(_clip(120))
    _g = field_validator("goal", mode="before")(_clip(400))


class FeatureOut(BaseModel):
    name: str
    description: str = ""
    user_value: str = ""
    phase: str = ""
    priority: str = "MUST"
    quality_notes: List[str] = Field(default_factory=list)
    source_section_ids: List[str] = Field(default_factory=list)
    quote: str = ""
    depends_on: List[str] = Field(default_factory=list)

    _n = field_validator("name", mode="before")(_clip(120))
    _d = field_validator("description", mode="before")(_clip(800))
    _u = field_validator("user_value", mode="before")(_clip(400))
    _ph = field_validator("phase", mode="before")(_clip(120))
    _p = field_validator("priority", mode="before")(_upper_choice(["MUST", "SHOULD", "COULD"], "MUST"))
    _qn = field_validator("quality_notes", mode="before")(_clip_list(300, 8))
    _s = field_validator("source_section_ids", mode="before")(_clip_list(40, 8))
    _q = field_validator("quote", mode="before")(_clip(500))
    _dep = field_validator("depends_on", mode="before")(_clip_list(120, 6))


class FeaturesOutput(BaseModel):
    phases: List[PhaseOut] = Field(default_factory=list)
    features: List[FeatureOut] = Field(default_factory=list)


FEATURES_PROMPT = register(Prompt(
    id="plan_features",
    version="1.2.0",
    system=(
        "You are a product manager turning an understood product into a delivery plan made of phases and features. "
        "A FEATURE is a user-facing capability or a clearly separate piece of the product, named in plain product "
        "language (good: 'Conversation memory', 'Crisis safety response', 'Voice messages', 'Weekly activity "
        "notification', 'Sign up and sign in'; bad: 'ChromaDB integration', 'TTFT endpoint', 'POST /auth/register'). "
        "Feature names never contain technology, framework, library or protocol names (no LangGraph, ChromaDB, "
        "FastAPI, Whisper, Redis, WebSocket, vector, API): describe what it does for the user or the team instead "
        "(e.g. 'Conversation memory', not 'Persistent memory and vector storage'; 'Mood-aware replies', not "
        "'LangGraph multi-agent orchestration'). "
        "Rules: (1) cover EVERYTHING the document asks for: every capability, every phase deliverable, and the "
        "groundwork the product needs (project setup, data storage, testing and release). Keep features small "
        "enough to finish in 2-6 days of work: one feature per distinct thing a user can do or experience, so a "
        "capability like 'mood detection and tone switching' becomes two features. A typical app has 12-30 "
        "features. (2) Technical requirements (performance targets, security, data isolation, chosen technologies) "
        "are NOT features: attach them as short `quality_notes` to the feature they constrain. Only when one "
        "applies to the whole product, add it to a feature such as 'Security and privacy safeguards'. "
        "(3) Put each feature in the phase where it is built. If phases are given, use EXACTLY those phase names "
        "and return them unchanged in `phases`; otherwise propose 3-6 phases in a sensible build order "
        "(foundations first, then the core experience, then secondary features, then hardening and launch). "
        "(4) Order features inside a phase in build order; `depends_on` lists only the features that must be "
        "completely finished before this one can start at all (most features have none; a team works on several "
        "features at once). Names of other features in your "
        "output that must be built first. (5) `source_section_ids` cite where the feature comes from; `quote` is a "
        "short verbatim snippet from that section. (6) priority: MUST, SHOULD or COULD. "
        'Return ONE JSON object: {"phases": [{"name": str, "goal": str}], "features": [{"name": str, '
        '"description": str (1-2 sentences, what the user gets), "user_value": str (why it matters), "phase": str, '
        '"priority": "MUST"|"SHOULD"|"COULD", "quality_notes": [str], "source_section_ids": [str], "quote": str, '
        '"depends_on": [str]}]}. ' + UNTRUSTED_DATA_RULES
    ),
    user_template=(
        "Project brief (confirmed by the PM):\n{brief}\n\n"
        "Phases:\n{phases}\n\n"
        "Team roles: {roles}\n\n"
        "{note}Source document sections (each starts with its section_id):\n{sections}"
    ),
))


# ============================================================================ 3. tasks per feature

ROLES = ["FRONTEND", "BACKEND", "FULLSTACK", "DEVOPS", "QA", "DESIGN", "PM"]


class TaskOut(BaseModel):
    title: str
    description: str = ""
    steps: List[str] = Field(default_factory=list)
    acceptance_criteria: List[str] = Field(default_factory=list)
    estimate_days: float = 1.0
    role: str = "FULLSTACK"
    depends_on: List[str] = Field(default_factory=list)

    _t = field_validator("title", mode="before")(_clip(160))
    _d = field_validator("description", mode="before")(_clip(1200))
    _s = field_validator("steps", mode="before")(_clip_list(240, 8))
    _a = field_validator("acceptance_criteria", mode="before")(_clip_list(200, 6))
    _r = field_validator("role", mode="before")(_upper_choice(ROLES, "FULLSTACK"))
    _dep = field_validator("depends_on", mode="before")(_clip_list(160, 6))

    @field_validator("estimate_days", mode="before")
    @classmethod
    def _estimate(cls, value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return 1.0


class FeatureTasksOut(BaseModel):
    feature_key: str
    tasks: List[TaskOut] = Field(default_factory=list)


class TasksOutput(BaseModel):
    features: List[FeatureTasksOut] = Field(default_factory=list)


TASKS_PROMPT = register(Prompt(
    id="plan_tasks",
    version="1.1.0",
    system=(
        "You are a tech lead writing the backlog for features a small team will build. For EACH feature you are "
        "given, write 3-8 tasks that together deliver it, in the order they should be done. "
        "Language rules for `title`: plain words that say what gets delivered, like a PM would write it. "
        "Good: 'Show AI replies word by word as they stream in', 'Let users sign up with email and password', "
        "'Send a weekly activity summary as a push notification'. Bad: 'Implement TTFT endpoint', "
        "'POST /api/v1/auth/register', 'Configure ChromaDB user_id filter'. No URL paths, code identifiers, file "
        "names, numeric thresholds or protocol jargon in titles: put those details in `description` and `steps`, "
        "where developers need them. "
        "Each task: `description` (2-3 sentences: what and why, including any technical detail), `steps` (2-6 short "
        "ordered steps), `acceptance_criteria` (2-5 checks a reviewer can verify), `estimate_days` (one of 0.5, 1, "
        "2, 3 working days for one person; split anything bigger), `role` (FRONTEND, BACKEND, FULLSTACK, DEVOPS, "
        "QA, DESIGN or PM), `depends_on` (titles of earlier tasks of the SAME feature that must be FINISHED first; "
        "leave it empty when work can run side by side, e.g. a screen and the server work behind it are built in "
        "parallel against an agreed contract, and tests are written while the code is built). Respect the feature's "
        "quality notes. Do not repeat work that belongs to another listed feature. "
        'Return ONE JSON object: {"features": [{"feature_key": "F-1", "tasks": [{"title": str, "description": str, '
        '"steps": [str], "acceptance_criteria": [str], "estimate_days": number, "role": str, "depends_on": [str]}]}]} '
        "with one entry per feature you were given. " + UNTRUSTED_DATA_RULES
    ),
    user_template=(
        "Product: {product}\nPlatforms: {platforms}\nTeam roles: {roles}\n\n"
        "Other features in the plan (for context, do NOT write tasks for them): {others}\n\n"
        "{note}Features to break down:\n{features}"
    ),
))
