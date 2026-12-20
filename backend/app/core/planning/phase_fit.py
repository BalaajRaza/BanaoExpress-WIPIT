"""
Turn phase weights into working days that always fit the time available.

A model (or the rule-based fallback below) says how the effort divides between phases; this module does the
arithmetic, so a suggestion can never add up to more than the calendar holds: 5 weeks is 25 working days, and the
phases share those 25 days, minus a small contingency buffer on longer projects.
"""
import math
import re
from typing import Dict, List, Optional, Sequence

# Relative effort by what a phase's name says it is (first match wins). Used when no model is available, and as a
# sanity check on a model's answer.
_KIND_WEIGHTS = [
    (r"discover|research|requirement|scop|plan", 1.0),
    (r"design|ux|ui\b|prototype|wireframe", 1.5),
    (r"set ?up|foundation|infra|groundwork|bootstrap|scaffold", 1.5),
    (r"test|qa|quality|harden|stabili|polish|bug|uat|beta", 1.5),
    (r"launch|release|deploy|go[- ]live|rollout|handover|hand-off", 0.8),
    (r"core|mvp|build|develop|implement|feature|phase 1\b|main", 4.0),
    (r"secondary|extra|enhance|nice|phase [3-9]|v2|growth|scale", 2.5),
]
DEFAULT_WEIGHT = 2.5


def buffer_days(available: int) -> int:
    """Contingency kept free at the end: about 10% on projects of two weeks or more, none on shorter ones."""
    return int(round(available * 0.1)) if available >= 10 else 0


def weight_for(name: str, goal: str = "") -> float:
    text = f"{name} {goal}".lower()
    for pattern, weight in _KIND_WEIGHTS:
        if re.search(pattern, text):
            return weight
    return DEFAULT_WEIGHT


def default_phases(available: int) -> List[Dict[str, object]]:
    """Phases to suggest when the document defines none, sized for the time there is."""
    if available < 10:
        return [
            {"name": "Build", "goal": "Build the core of the product", "weight": 3.0},
            {"name": "Test and launch", "goal": "Test, fix and release", "weight": 1.0},
        ]
    if available < 30:
        return [
            {"name": "Foundations", "goal": "Set up the project, data and sign-in", "weight": 1.0},
            {"name": "Core experience", "goal": "Build what users came for", "weight": 3.0},
            {"name": "Testing and launch", "goal": "Test, fix and release", "weight": 1.2},
        ]
    return [
        {"name": "Foundations", "goal": "Set up the project, data and sign-in", "weight": 1.2},
        {"name": "Core experience", "goal": "Build what users came for", "weight": 4.0},
        {"name": "Secondary features", "goal": "Everything that makes it complete", "weight": 2.0},
        {"name": "Testing and launch", "goal": "Harden, test and release", "weight": 1.5},
    ]


def fit(weights: Sequence[float], days: int) -> List[int]:
    """Split `days` between phases in proportion to `weights`: every phase gets at least one day and the parts add
    up to exactly `days` (largest-remainder rounding). Needs days >= number of phases."""
    n = len(weights)
    if n == 0:
        return []
    if days < n:
        raise ValueError(f"{n} phases don't fit in {days} working day{'s' if days != 1 else ''}. Remove a phase "
                         f"or give the project more time.")
    clean = [w if w and w > 0 else 0.0 for w in weights]
    total = sum(clean)
    if total <= 0:
        clean, total = [1.0] * n, float(n)
    spare = days - n                                   # one day each is guaranteed; share out the rest
    raw = [spare * w / total for w in clean]
    parts = [1 + math.floor(r) for r in raw]
    left = days - sum(parts)
    by_remainder = sorted(range(n), key=lambda i: (raw[i] - math.floor(raw[i]), clean[i]), reverse=True)
    for i in by_remainder[:left]:
        parts[i] += 1
    return parts


def plan_lengths(phases: List[Dict[str, object]], available: int,
                 weights: Optional[Sequence[float]] = None) -> Dict[str, object]:
    """Working days per phase for `available` days, keeping a buffer. `weights` defaults to the rule-based ones."""
    if available < 1:
        raise ValueError("Set a start date and a deadline first.")
    reserve = buffer_days(available)
    if available - reserve < len(phases):
        reserve = max(0, available - len(phases))
    ws = list(weights) if weights else [weight_for(str(p.get("name") or ""), str(p.get("goal") or "")) for p in phases]
    days = fit(ws, available - reserve)
    return {"days": days, "buffer_days": reserve}
