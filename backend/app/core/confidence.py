"""
Honest commit-match confidence (improve02 §8.2) and status rules (§8.3). Pure functions.

composite = Σ wᵢ·sᵢ over AVAILABLE signals / Σ wᵢ over those signals.
A task key in the branch name or commit message floors the composite at 0.90 (explicit human signal).
The LLM's self-reported confidence is not used.
"""
import re
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

WEIGHTS = {
    "criteria_addressed": 0.25,
    "semantic_similarity": 0.25,
    "files_in_expected_area": 0.20,
    "author_is_assignee": 0.15,
    "judge_relatedness": 0.15,
}
TASK_KEY_FLOOR = 0.90
WIP_MESSAGE = re.compile(r"\b(wip|chore|refactor|style|format|lint|typo|bump|merge branch 'main')\b", re.IGNORECASE)


def rescale_similarity(cosine: Optional[float]) -> Optional[float]:
    if cosine is None:
        return None
    return max(0.0, min(1.0, (cosine - 0.25) / 0.60))


def criteria_score(verdicts: Optional[Sequence[str]]) -> Optional[float]:
    if not verdicts:
        return None
    total = sum(1.0 if v == "ADDRESSED" else 0.5 if v == "PARTIAL" else 0.0 for v in verdicts)
    return total / len(verdicts)


def files_share(changed: Iterable[str], expected_prefixes: Iterable[str]) -> Optional[float]:
    prefixes = [p.strip().lstrip("./").strip("/") for p in expected_prefixes if p and p.strip().strip("/")]
    files = [f for f in changed if f]
    if not prefixes or not files:
        return None
    hits = sum(1 for f in files if any(f == p or f.startswith(p + "/") for p in prefixes))
    return hits / len(files)


def author_signal(author_user_id: Optional[str], assignee_id: Optional[str]) -> Tuple[Optional[float], str]:
    if not assignee_id:
        return 0.5, "Task is unassigned"
    if not author_user_id:
        return None, "Commit author is not mapped to a team member"
    if author_user_id == assignee_id:
        return 1.0, "Commit author is the task's assignee"
    return 0.0, "Commit author is not the assignee"


def _signal(name, value, explanation, display=None):
    weight = WEIGHTS[name]
    return {
        "name": name, "value": None if value is None else round(float(value), 4), "weight": weight,
        "contribution": None if value is None else round(float(value) * weight, 4),
        "display": display, "explanation": explanation,
    }


def composite(
    *,
    verdicts: Optional[Sequence[str]],
    cosine: Optional[float],
    changed_files: Sequence[str],
    expected_prefixes: Sequence[str],
    expected_source: str,
    author: Tuple[Optional[float], str],
    related: Optional[bool],
    task_key: Optional[str],
    key_referenced: bool,
) -> Tuple[float, List[Dict]]:
    crit = criteria_score(verdicts)
    addressed = sum(1 for v in (verdicts or []) if v == "ADDRESSED")
    sim = rescale_similarity(cosine)
    share = files_share(changed_files, expected_prefixes)
    signals = [
        _signal("criteria_addressed", crit,
                f"{addressed} of {len(verdicts)} acceptance criteria addressed by this commit" if verdicts
                else "No per-criterion verdict available", display=f"{addressed}/{len(verdicts)}" if verdicts else None),
        _signal("semantic_similarity", sim,
                f"Embedding similarity {cosine:.2f} between the commit's intent and the task (rescaled)" if cosine is not None
                else "No similarity available"),
        _signal("files_in_expected_area", share,
                f"{share:.0%} of changed files are under the task's {expected_source}" if share is not None
                else "Task has no expected code area yet", display=f"{share:.0%}" if share is not None else None),
        _signal("author_is_assignee", author[0], author[1]),
        _signal("judge_relatedness", None if related is None else (1.0 if related else 0.0),
                "Judge considers the change related to this task" if related
                else "Judge considers the change unrelated" if related is False else "No judge verdict"),
    ]
    available = [s for s in signals if s["value"] is not None]
    total_w = sum(s["weight"] for s in available)
    score = sum(s["contribution"] for s in available) / total_w if total_w else 0.0
    key_signal = {
        "name": "task_key_referenced", "value": 1.0 if key_referenced else None, "weight": None, "contribution": None,
        "display": task_key if key_referenced else None,
        "explanation": (f"Task key {task_key} appears in the branch or commit message: score floored at {TASK_KEY_FLOOR}"
                        if key_referenced else "Task key not mentioned in the branch or commit message"),
    }
    signals.append(key_signal)
    if key_referenced:
        score = max(score, TASK_KEY_FLOOR)
    return round(score, 4), signals


def suggest_status(
    *,
    related: bool,
    all_criteria_addressed: bool,
    any_progress: bool,
    on_default_branch: bool,
    commit_message: str,
) -> str:
    """§8.3: separate from match confidence. Returns IN_REVIEW | IN_REVIEW | DONE | NO_CHANGE."""
    if not related:
        return "NO_CHANGE"
    if all_criteria_addressed:
        return "DONE" if on_default_branch else "IN_REVIEW"
    if not any_progress and WIP_MESSAGE.search(commit_message or ""):
        return "NO_CHANGE"
    return "IN_REVIEW"
