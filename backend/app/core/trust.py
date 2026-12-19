"""
Trust-level gating (improve02 §4.3).

The reconciler decides *what* it believes (match, recommended status, confidence).
This module decides *what WIPIT is allowed to do about it* at the project's trust level.
It is a pure function so the rules are easy to test and to explain in the UI.
"""
from dataclasses import dataclass
from typing import Optional

TRUST_LEVELS = ("SHADOW", "ASSISTED", "AUTONOMOUS")
EARLY_STATUSES = ("TO_DO",)


@dataclass(frozen=True)
class GateDecision:
    action: str   # AUTO_APPLY | SUGGEST | IGNORE
    reason: str   # plain-language explanation shown in the Why panel


def gate_commit_match(
    *,
    trust_level: str,
    reconciler_action: str,
    recommended_status: str,
    current_status: Optional[str],
    engine: str,
    on_default_branch: bool,
) -> GateDecision:
    """
    reconciler_action: AUTO_APPLY | FLAG_FOR_REVIEW | IGNORE (from confidence thresholds)
    engine: LLM | HEURISTIC | HYBRID | DETERMINISTIC
    on_default_branch: the commit is on (or merges into) the project's tracked default branch
    """
    from app.core.task_status import normalize
    recommended_status, current_status = normalize(recommended_status), normalize(current_status)
    level = (trust_level or "SHADOW").upper()
    if level not in TRUST_LEVELS:
        level = "SHADOW"

    if reconciler_action == "IGNORE" or recommended_status in (None, "", "NO_CHANGE"):
        return GateDecision("IGNORE", "Below the review threshold; recorded as related activity only.")

    if reconciler_action != "AUTO_APPLY":
        return GateDecision("SUGGEST", "Confidence is below the auto-apply threshold, so the PM decides.")

    if engine == "HEURISTIC":
        return GateDecision(
            "SUGGEST",
            "Produced by the fallback heuristic (no AI model available); fallback results are never applied automatically.",
        )

    if level == "SHADOW":
        return GateDecision("SUGGEST", "Shadow mode: WIPIT only suggests; the card waits in In Review for the PM.")

    is_start = recommended_status == "IN_REVIEW" and current_status in EARLY_STATUSES

    if level == "ASSISTED":
        if is_start:
            return GateDecision("AUTO_APPLY", "Assisted mode: code landing for a task (to In Review) is applied automatically.")
        return GateDecision("SUGGEST", "Assisted mode: marking work done needs the PM.")

    # AUTONOMOUS
    if recommended_status == "IN_REVIEW":
        return GateDecision("AUTO_APPLY", "Autonomous mode: moving work to In Review is applied automatically.")
    if recommended_status == "DONE":
        if on_default_branch:
            return GateDecision("AUTO_APPLY", "Autonomous mode: completion on the tracked default branch is applied automatically.")
        return GateDecision("SUGGEST", "Autonomous mode: completion outside the default branch needs the PM.")
    return GateDecision("SUGGEST", "Status change type requires the PM.")
