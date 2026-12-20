"""
Explainable assignment ranker v1 (improve02 §7).

Score = Σ wᵢ·vᵢ over factors WITH data / Σ wᵢ over those same factors. A factor without data is reported
as "not available" and does not count (never silently zero, never an invented neutral value).
Assignment is always a suggestion; reassignment is never automatic (§4.3).
"""
import subprocess
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import Dict, Iterable, List, Optional, Set, Tuple

WEIGHTS = {"role_fit": 0.35, "code_ownership": 0.30, "skill_match": 0.15, "workload_headroom": 0.15, "seniority_fit": 0.05}
SIZE_POINTS = {"S": 1, "M": 3, "L": 5}
UNASSIGNED_BELOW = 0.35
NON_CODE_ROLES = {"PM", "DESIGN"}


@dataclass
class Member:
    ref: str                       # user id (project) or email (onboarding roster)
    name: str
    role: str
    identities: Set[str] = field(default_factory=set)   # lower-case emails/usernames for ownership lookup
    skills: Set[str] = field(default_factory=set)
    capacity_points: Optional[float] = None
    open_points: float = 0.0
    seniority: Optional[str] = None


@dataclass
class TaskSpec:
    title: str
    target_role: str
    skill_tags: List[str]
    expected_paths: List[str]
    size: str
    priority: str


@dataclass
class Ranked:
    member: Member
    score: float
    signals: List[Dict]


# ----------------------------------------------------------------------------- code ownership from git

def compute_path_ownership(repo_path: str, days: int = 180, max_commits: int = 2000) -> Dict[str, Dict[str, float]]:
    """{path_prefix: {author_email_lower: share}} from `git log --numstat`, recency-weighted (half-life 90 days)."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    try:
        out = subprocess.run(
            ["git", "log", f"--since={since}", f"-n{max_commits}", "--numstat", "--format=%x00%ae%x00%ct"],
            cwd=repo_path, capture_output=True, text=True, timeout=60, check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    now = datetime.now(timezone.utc).timestamp()
    churn: Dict[str, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
    email, weight = None, 1.0
    for line in out.splitlines():
        if line.startswith("\x00"):
            parts = line.split("\x00")
            email = (parts[1] or "").strip().lower()
            try:
                age_days = max(0.0, (now - float(parts[2])) / 86400)
            except (IndexError, ValueError):
                age_days = 0.0
            weight = 0.5 ** (age_days / 90.0)
            continue
        cols = line.split("\t")
        if len(cols) != 3 or not email:
            continue
        added, deleted, path = cols
        lines = (int(added) if added.isdigit() else 1) + (int(deleted) if deleted.isdigit() else 0)
        parts = path.replace("\\", "/").split("/")[:-1]
        for depth in range(1, min(4, len(parts)) + 1):
            churn["/".join(parts[:depth])][email] += lines * weight
    ownership: Dict[str, Dict[str, float]] = {}
    for prefix, by_author in churn.items():
        total = sum(by_author.values()) or 1.0
        ownership[prefix] = {a: v / total for a, v in by_author.items()}
    return ownership


def ownership_share(member: Member, expected_paths: Iterable[str], ownership: Dict[str, Dict[str, float]]) -> Tuple[Optional[float], Optional[str]]:
    """Best share of recent changes the member has under any expected path (longest matching prefix)."""
    best, best_prefix = None, None
    for path in expected_paths:
        clean = path.strip().lstrip("./").strip("/").replace("\\", "/")
        parts = clean.split("/") if clean else []
        for depth in range(len(parts), 0, -1):
            prefix = "/".join(parts[:depth])
            if prefix in ownership:
                share = max((ownership[prefix].get(i, 0.0) for i in member.identities), default=0.0)
                if best is None or share > best:
                    best, best_prefix = share, prefix
                break
    return best, best_prefix


# ----------------------------------------------------------------------------- ranking

def _signal(name, value, explanation, display=None):
    weight = WEIGHTS[name]
    return {"name": name, "value": None if value is None else round(float(value), 4), "weight": weight,
            "contribution": None if value is None else round(float(value) * weight, 4),
            "display": display, "explanation": explanation}


def _role_fit(task_role: str, member_role: str) -> float:
    task_role, member_role = (task_role or "FULLSTACK").upper(), (member_role or "FULLSTACK").upper()
    if task_role == member_role:
        return 1.0
    if "FULLSTACK" in (task_role, member_role) and {task_role, member_role} <= {"FULLSTACK", "FRONTEND", "BACKEND"}:
        return 0.6
    return 0.0


def rank(task: TaskSpec, members: List[Member], ownership: Dict[str, Dict[str, float]],
         batch_points: Dict[str, float]) -> List[Ranked]:
    code_task = (task.target_role or "").upper() not in NON_CODE_ROLES
    candidates = [m for m in members if not (code_task and m.role.upper() in NON_CODE_ROLES)] or list(members)
    pts = SIZE_POINTS.get(task.size, 3)
    ranked: List[Ranked] = []
    for m in candidates:
        role = _role_fit(task.target_role, m.role)
        signals = [_signal("role_fit", role, f"{m.role.title()} member for a {(task.target_role or 'fullstack').lower()} task")]

        if not ownership:
            signals.append(_signal("code_ownership", None, "No repository history analysed"))
        elif not task.expected_paths:
            signals.append(_signal("code_ownership", None, "Task has no expected code area"))
        else:
            share, prefix = ownership_share(m, task.expected_paths, ownership)
            if share is None:
                signals.append(_signal("code_ownership", None, "Expected area has no history yet (new code)"))
            else:
                signals.append(_signal("code_ownership", share, f"{share:.0%} of recent changes under {prefix}/",
                                       display=f"{share:.0%}"))

        if not m.skills:
            signals.append(_signal("skill_match", None, "No skills recorded for this member"))
        elif not task.skill_tags:
            signals.append(_signal("skill_match", None, "Task has no skill tags"))
        else:
            tags = {t.lower() for t in task.skill_tags}
            jaccard = len(tags & m.skills) / len(tags | m.skills)
            matched = ", ".join(sorted(tags & m.skills)) or "none"
            signals.append(_signal("skill_match", jaccard, f"Matching skills: {matched}"))

        load = m.open_points + batch_points.get(m.ref, 0.0)
        if m.capacity_points:
            headroom = max(0.0, 1.0 - (load + pts) / m.capacity_points)
            signals.append(_signal("workload_headroom", headroom,
                                   f"{load:.0f} of {m.capacity_points:.0f} points already planned",
                                   display=f"{max(0.0, m.capacity_points - load):.0f} pts free"))
        else:
            signals.append(_signal("workload_headroom", None,
                                   f"Capacity not set ({load:.0f} points suggested so far in this batch)"))

        if not m.seniority:
            signals.append(_signal("seniority_fit", None, "Seniority not recorded"))
        else:
            senior = m.seniority.upper() in ("SENIOR", "LEAD")
            high = (task.priority or "").upper() in ("CRITICAL", "HIGH")
            value = 1.0 if senior == high else 0.5
            signals.append(_signal("seniority_fit", value, f"{m.seniority.title()} for a {task.priority.lower()} task"))

        available = [s for s in signals if s["value"] is not None]
        total_weight = sum(s["weight"] for s in available)
        score = sum(s["contribution"] for s in available) / total_weight if total_weight else 0.0
        ranked.append(Ranked(member=m, score=round(score, 4), signals=signals))
    ranked.sort(key=lambda r: r.score, reverse=True)
    return ranked


@dataclass
class Suggestion:
    task_index: int
    chosen: Optional[Ranked]
    ranked: List[Ranked]
    note: Optional[str]


def assign_batch(tasks: List[TaskSpec], members: List[Member], ownership: Dict[str, Dict[str, float]]) -> List[Suggestion]:
    """Rank each task in order, updating provisional workload so one strong owner doesn't get everything (§7.2)."""
    batch_points: Dict[str, float] = defaultdict(float)
    suggestions: List[Suggestion] = []
    for i, task in enumerate(tasks):
        ranked = rank(task, members, ownership, batch_points)
        if not ranked or ranked[0].score < UNASSIGNED_BELOW:
            role = (task.target_role or "fullstack").lower()
            suggestions.append(Suggestion(i, None, ranked, f"No strong match: no {role} member scores above {UNASSIGNED_BELOW:.2f}"))
            continue
        chosen, note = ranked[0], None
        pts = SIZE_POINTS.get(task.size, 3)
        shares = [batch_points.get(m.ref, 0.0) for m in members] or [0.0]
        fair = max(median(shares), pts)
        if batch_points.get(chosen.member.ref, 0.0) + pts > 1.5 * fair + pts:
            alt = next((r for r in ranked[1:] if chosen.score - r.score <= 0.10 and r.score >= UNASSIGNED_BELOW), None)
            if alt:
                note = (f"Balanced workload: {chosen.member.name} already has "
                        f"{batch_points[chosen.member.ref]:.0f} points in this batch, so the next-best match was chosen")
                chosen = alt
        batch_points[chosen.member.ref] += pts
        suggestions.append(Suggestion(i, chosen, ranked, note))
    return suggestions
