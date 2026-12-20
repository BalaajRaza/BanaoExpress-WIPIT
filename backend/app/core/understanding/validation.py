"""
Deterministic validation of decomposition output (improve02 §6.2.2). Pure functions.

Hard problems (trigger the one repair retry): unknown/unconfirmed requirement keys, wrong criteria count.
After repair, remaining problems are kept as visible `issues` on the proposal instead of being hidden.
"""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set

from app.core.understanding.contracts import ProposedTask

MAX_CRITERION_CHARS = 200


@dataclass
class ValidatedTask:
    task: ProposedTask
    requirement_keys: List[str]
    depends_on_titles: List[str]
    issues: List[str] = field(default_factory=list)
    path_notes: Dict[str, str] = field(default_factory=dict)   # path -> "exists" | "new area"


def hard_problems(tasks: List[ProposedTask], confirmed_keys: Set[str]) -> List[str]:
    problems = []
    for t in tasks:
        valid = [k for k in t.requirement_keys if k in confirmed_keys]
        if not valid:
            problems.append(f"Task '{t.title}' must reference at least one of these requirement keys: "
                            f"{', '.join(sorted(confirmed_keys))}.")
        if not 2 <= len(t.acceptance_criteria) <= 5:
            problems.append(f"Task '{t.title}' has {len(t.acceptance_criteria)} acceptance criteria; use 2 to 5.")
    return problems


def _find_cycle_edges(graph: Dict[str, List[str]]) -> Set[tuple]:
    """Return edges that close a cycle (DFS back-edges)."""
    state: Dict[str, int] = {}
    back: Set[tuple] = set()

    def visit(node: str):
        state[node] = 1
        for nxt in graph.get(node, []):
            if state.get(nxt) == 1:
                back.add((node, nxt))
            elif state.get(nxt) is None:
                visit(nxt)
        state[node] = 2

    for node in list(graph):
        if state.get(node) is None:
            visit(node)
    return back


def validate_tasks(
    tasks: List[ProposedTask],
    confirmed_keys: Set[str],
    existing_titles: Iterable[str] = (),
    repo_root: Optional[str] = None,
) -> List[ValidatedTask]:
    existing = {t.strip().lower() for t in existing_titles}
    seen: Set[str] = set()
    results: List[ValidatedTask] = []

    for t in tasks:
        title_key = t.title.strip().lower()
        if title_key in existing or title_key in seen:
            continue  # duplicate titles are rejected (§6.2.2)
        seen.add(title_key)
        issues: List[str] = []

        keys = [k for k in t.requirement_keys if k in confirmed_keys]
        dropped = [k for k in t.requirement_keys if k not in confirmed_keys]
        if dropped:
            issues.append(f"Removed unknown or unconfirmed requirement keys: {', '.join(dropped)}")
        if not keys:
            issues.append("Not linked to a confirmed requirement (untraced)")

        criteria = list(t.acceptance_criteria)
        if t.size == "L" and len(criteria) > 5:
            issues.append("Large task with many criteria: consider splitting")
        if len(criteria) > 5:
            criteria = criteria[:5]
            issues.append("Kept the first 5 acceptance criteria")
        if len(criteria) < 2:
            issues.append("Needs at least 2 acceptance criteria")
        trimmed = []
        for c in criteria:
            if len(c) > MAX_CRITERION_CHARS:
                issues.append("A criterion was shortened to 200 characters")
                c = c[:MAX_CRITERION_CHARS].rstrip() + "…"
            trimmed.append(c)

        path_notes: Dict[str, str] = {}
        if repo_root:
            root = Path(repo_root)
            for path in t.expected_paths:
                clean = path.strip().lstrip("./").rstrip("/")
                if clean:
                    path_notes[path] = "exists" if (root / clean).exists() else "new area"

        fixed = t.model_copy(update={"acceptance_criteria": trimmed})
        results.append(ValidatedTask(task=fixed, requirement_keys=keys, depends_on_titles=list(t.depends_on_titles),
                                     issues=issues, path_notes=path_notes))

    # Dependencies: resolve within this output, drop unknown names, break cycles.
    by_title = {v.task.title.strip().lower(): v for v in results}
    for v in results:
        resolved, unknown = [], []
        for name in v.depends_on_titles:
            key = name.strip().lower()
            if key in by_title and key != v.task.title.strip().lower():
                resolved.append(by_title[key].task.title)
            else:
                unknown.append(name)
        if unknown:
            v.issues.append(f"Dropped dependencies that don't match a task here: {', '.join(unknown)}")
        v.depends_on_titles = resolved

    graph = {v.task.title: list(v.depends_on_titles) for v in results}
    for src, dst in _find_cycle_edges(graph):
        owner = next(v for v in results if v.task.title == src)
        owner.depends_on_titles = [d for d in owner.depends_on_titles if d != dst]
        owner.issues.append(f"Removed a circular dependency on '{dst}'")
    return results
