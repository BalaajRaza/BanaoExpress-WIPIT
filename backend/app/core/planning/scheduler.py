"""
Deterministic scheduler (docs/plan_planning_v2.md §2 step 5). No AI, pure functions.

Time is measured in *working-day slots*: slot 0 is the first working day on or after the start date.
A task of 1.5 days occupies a member from slot s to s+1.5; it is planned from day floor(s) to day ceil(s+1.5)-1.

1. Phase windows: fixed lengths (from the document or the PM) are kept. Phases without a length share the
   remaining working days up to the deadline in proportion to their effort; without a deadline they get
   exactly the time their work needs.
2. Tasks are placed phase by phase, in dependency order, then priority, then feature order, on the member
   (or role-compatible member) who can start them earliest, never before their phase window opens.
3. Anything that does not fit its window is reported as an overload with concrete numbers.
"""
import math
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

PRIORITY_RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
DEV_ROLES = {"FRONTEND", "BACKEND", "FULLSTACK", "DEVOPS", "QA", "DESIGN", "PM"}


# ----------------------------------------------------------------------------- calendar

@dataclass
class Calendar:
    start: date
    working_days: str = "1111100"          # Mon..Sun
    holidays: Set[date] = field(default_factory=set)

    def is_working(self, d: date) -> bool:
        mask = self.working_days if len(self.working_days) == 7 and "1" in self.working_days else "1111100"
        return mask[d.weekday()] == "1" and d not in self.holidays

    def day(self, slot: int) -> date:
        """Date of working-day slot `slot` (0-based)."""
        d = self.start
        while not self.is_working(d):
            d += timedelta(days=1)
        remaining = slot
        while remaining > 0:
            d += timedelta(days=1)
            if self.is_working(d):
                remaining -= 1
        return d

    def slots_until(self, end: date) -> int:
        """Number of working days from start up to and including `end`."""
        n, d = 0, self.start
        while d <= end:
            if self.is_working(d):
                n += 1
            d += timedelta(days=1)
        return n

    def slot_of(self, d: date) -> int:
        """Slot index of the first working day on or after `d`."""
        if d <= self.start:
            return 0
        return self.slots_until(d - timedelta(days=1))


# ----------------------------------------------------------------------------- inputs / outputs

@dataclass
class PhaseIn:
    id: str
    name: str
    duration_days: Optional[int] = None    # working days, when fixed
    start_date: Optional[date] = None      # when fixed by the PM


@dataclass
class TaskIn:
    id: str
    phase_id: Optional[str]
    estimate_days: float
    depends_on: List[str] = field(default_factory=list)
    assignee: Optional[str] = None
    assignee_locked: bool = True           # False: the assignee is only a suggestion
    role: str = "FULLSTACK"
    priority: str = "MEDIUM"
    order: int = 0                         # feature order, then task order
    done: bool = False


@dataclass
class MemberIn:
    ref: str
    role: str = "FULLSTACK"
    availability: float = 1.0              # 0..1 share of a working day


@dataclass
class TaskSlot:
    id: str
    start: date
    end: date
    member: Optional[str]


@dataclass
class PhaseWindow:
    id: str
    name: str
    start: date
    end: date
    duration_days: int
    effort_days: float
    needed_days: int                       # working days the work actually takes
    overflow_days: int                     # > 0 when the work runs past the window


@dataclass
class ScheduleResult:
    tasks: Dict[str, TaskSlot]
    phases: List[PhaseWindow]
    finish: Optional[date]
    deadline: Optional[date]
    warnings: List[Dict[str, object]]

    @property
    def fits(self) -> bool:
        return not self.warnings


# ----------------------------------------------------------------------------- helpers

def _compatible(member: MemberIn, role: str) -> bool:
    role = (role or "FULLSTACK").upper()
    mrole = (member.role or "FULLSTACK").upper()
    if role == mrole:
        return True
    if mrole == "FULLSTACK" and role in ("FRONTEND", "BACKEND", "FULLSTACK"):
        return True
    if role == "FULLSTACK" and mrole in ("FRONTEND", "BACKEND"):
        return True
    return False


def _topo(tasks: Sequence[TaskIn]) -> List[TaskIn]:
    """Dependency order (ties broken by priority, then feature/task order). Cycles are broken, never fatal."""
    by_id = {t.id: t for t in tasks}
    indeg: Dict[str, int] = {t.id: 0 for t in tasks}
    children: Dict[str, List[str]] = {t.id: [] for t in tasks}
    for t in tasks:
        for d in t.depends_on:
            if d in by_id and d != t.id:
                indeg[t.id] += 1
                children[d].append(t.id)

    def key(tid: str) -> Tuple[int, int]:
        t = by_id[tid]
        return PRIORITY_RANK.get((t.priority or "MEDIUM").upper(), 2), t.order

    ready = sorted([tid for tid, n in indeg.items() if n == 0], key=key)
    out: List[TaskIn] = []
    seen: Set[str] = set()
    while len(out) < len(tasks):
        if not ready:  # cycle: release the best remaining task
            rest = sorted([tid for tid in by_id if tid not in seen], key=key)
            ready = [rest[0]]
        tid = ready.pop(0)
        if tid in seen:
            continue
        seen.add(tid)
        out.append(by_id[tid])
        for c in children[tid]:
            indeg[c] -= 1
            if indeg[c] <= 0 and c not in seen:
                ready.append(c)
        ready.sort(key=key)
    return out


# ----------------------------------------------------------------------------- main entry point

def schedule(
    calendar: Calendar,
    phases: Sequence[PhaseIn],
    tasks: Sequence[TaskIn],
    members: Sequence[MemberIn],
    deadline: Optional[date] = None,
) -> ScheduleResult:
    lanes = list(members) or [MemberIn(ref="__team__", role="FULLSTACK", availability=1.0)]
    team_capacity = sum(max(0.1, min(1.0, m.availability)) for m in lanes)
    phase_ids = [p.id for p in phases]
    open_tasks = [t for t in tasks if not t.done]

    effort: Dict[Optional[str], float] = {}
    for t in open_tasks:
        pid = t.phase_id if t.phase_id in phase_ids else (phase_ids[-1] if phase_ids else None)
        effort[pid] = effort.get(pid, 0.0) + max(0.5, t.estimate_days)

    # ---- 1. phase lengths (in working days)
    total_slots = calendar.slots_until(deadline) if deadline else None
    lengths: Dict[str, Optional[int]] = {p.id: p.duration_days for p in phases}
    fixed_total = sum(v for v in lengths.values() if v)
    flexible = [p.id for p in phases if not lengths[p.id]]
    needs = {pid: max(2, math.ceil(effort.get(pid, 0.0) / team_capacity)) for pid in phase_ids}
    if flexible:
        if total_slots is not None and total_slots - fixed_total >= 2 * len(flexible):
            remaining = total_slots - fixed_total
            weight = sum(needs[pid] for pid in flexible) or 1
            assigned = 0
            for i, pid in enumerate(flexible):
                share = remaining - assigned if i == len(flexible) - 1 else max(2, round(remaining * needs[pid] / weight))
                lengths[pid] = max(2, share)
                assigned += lengths[pid]
        else:
            for pid in flexible:
                lengths[pid] = needs[pid]

    # ---- 2. phase windows, in order (a PM-fixed start date wins)
    windows: Dict[str, Tuple[int, int]] = {}
    cursor = 0
    for p in phases:
        start = calendar.slot_of(p.start_date) if p.start_date else cursor
        start = max(start, 0)
        windows[p.id] = (start, start + int(lengths[p.id] or 1))
        cursor = windows[p.id][1]

    # ---- 3. place tasks
    free_at: Dict[str, float] = {m.ref: 0.0 for m in lanes}
    end_of: Dict[str, float] = {}
    placed: Dict[str, TaskSlot] = {}
    order = {pid: i for i, pid in enumerate(phase_ids)}
    by_phase: Dict[Optional[str], List[TaskIn]] = {}
    for t in open_tasks:
        pid = t.phase_id if t.phase_id in phase_ids else (phase_ids[-1] if phase_ids else None)
        by_phase.setdefault(pid, []).append(t)

    phase_end_actual: Dict[Optional[str], float] = {}
    for pid in sorted(by_phase, key=lambda x: order.get(x, 10 ** 6)):
        window_start = windows[pid][0] if pid in windows else 0
        for t in _topo(by_phase[pid]):
            earliest = float(window_start)
            for dep in t.depends_on:
                if dep in end_of:
                    earliest = max(earliest, end_of[dep])
            candidates = [m for m in lanes if m.ref == t.assignee] if (t.assignee and t.assignee_locked) else []
            if not candidates:
                candidates = [m for m in lanes if _compatible(m, t.role)] or list(lanes)
            best, best_start = None, None
            for m in candidates:
                s = max(earliest, free_at[m.ref])
                # Earliest start wins; on a tie, keep the suggested owner.
                if best_start is None or s < best_start - 1e-9 or (abs(s - best_start) < 1e-9 and m.ref == t.assignee):
                    best, best_start = m, s
            assert best is not None and best_start is not None
            duration = max(0.5, t.estimate_days) / max(0.1, min(1.0, best.availability))
            finish = best_start + duration
            free_at[best.ref] = finish
            end_of[t.id] = finish
            phase_end_actual[pid] = max(phase_end_actual.get(pid, 0.0), finish)
            placed[t.id] = TaskSlot(
                id=t.id,
                start=calendar.day(int(math.floor(best_start + 1e-9))),
                end=calendar.day(max(int(math.floor(best_start + 1e-9)), int(math.ceil(finish - 1e-9)) - 1)),
                member=None if best.ref == "__team__" else best.ref,
            )

    # ---- 4. windows, overloads, finish
    warnings: List[Dict[str, object]] = []
    result_phases: List[PhaseWindow] = []
    for p in phases:
        start, end = windows[p.id]
        actual_end = math.ceil(phase_end_actual.get(p.id, start) - 1e-9)
        overflow = max(0, actual_end - end)
        result_phases.append(PhaseWindow(
            id=p.id, name=p.name, start=calendar.day(start), end=calendar.day(max(start, end - 1)),
            duration_days=end - start, effort_days=round(effort.get(p.id, 0.0), 1),
            needed_days=max(0, actual_end - start), overflow_days=overflow,
        ))
        if overflow:
            capacity = round((end - start) * team_capacity, 1)
            work = round(effort.get(p.id, 0.0), 1)
            days = f"{overflow} working day{'' if overflow == 1 else 's'}"
            cause = "CAPACITY" if work > capacity else "SEQUENCING"
            if work > capacity:
                why = f"needs about {work} person-days of work but the team has {capacity} in that time"
            else:
                why = ("has enough people in total, but its tasks wait on each other or need the same role, "
                       "so they can't all run side by side")
            warnings.append({
                "kind": "PHASE_OVERLOAD", "phase_id": p.id, "phase": p.name, "overflow_days": overflow,
                "effort_days": work, "capacity_days": capacity, "cause": cause,
                "message": f"{p.name} {why}. It runs {days} past its end.",
            })

    last_slot = max([math.ceil(v - 1e-9) for v in end_of.values()] + [w[1] for w in windows.values()] + [0])
    finish = calendar.day(max(0, last_slot - 1)) if (end_of or windows) else None
    if deadline and finish and finish > deadline:
        late = calendar.slots_until(finish) - calendar.slots_until(deadline)
        warnings.append({
            "kind": "PAST_DEADLINE", "overflow_days": late,
            "message": f"The plan finishes on {finish.strftime('%a %d %b')}, {late} working day{'' if late == 1 else 's'} after the deadline.",
        })
    return ScheduleResult(tasks=placed, phases=result_phases, finish=finish, deadline=deadline, warnings=warnings)


def parse_holidays(values: Iterable[str]) -> Set[date]:
    out: Set[date] = set()
    for v in values or []:
        try:
            out.add(date.fromisoformat(str(v)[:10]))
        except ValueError:
            continue
    return out
