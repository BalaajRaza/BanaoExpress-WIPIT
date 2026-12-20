"""
Dependency radar (improve02 §9.2) and cited pulse (§9.1). Deterministic: every claim cites its source facts.

Radar signals for a blocked task T whose blocker B is not DONE:
  STALLED_BLOCKER  - B has no matched commits for N days while T is assigned
  BLOCKER_REOPENED - a match that advanced B was undone in the last 7 days
  WORKAROUND       - commits matched to T touch B's expected code area (sign of working around the blocker)
Each flag is a RISK_FLAG AIDecision, upserted (one PROPOSED flag per task+signal) so repeated loads don't duplicate.
"""
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models import AIDecision, Commit, Reconciliation, Task
from app.services.decision_service import decision_service, signal

STALL_DAYS = 3
SEVERITY = {"STALLED_BLOCKER": 2, "WORKAROUND": 2, "BLOCKER_REOPENED": 1}


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    return None if dt is None else (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))


def _label(t: Task) -> str:
    return f"{t.key} {t.title}" if getattr(t, "key", None) else t.title


def _json_list(value) -> List[str]:
    try:
        parsed = json.loads(value) if isinstance(value, str) else (value or [])
        return parsed if isinstance(parsed, list) else []
    except (TypeError, ValueError):
        return []


def _activity_by_task(db: Session, task_ids) -> Dict[str, tuple]:
    """Task id -> (when, commit sha) of its latest kept commit match, for many tasks in one query."""
    latest: Dict[str, tuple] = {}
    if not task_ids:
        return latest
    rows = (db.query(Reconciliation.task_id, Reconciliation.created_at, Reconciliation.commit_sha)
            .filter(Reconciliation.task_id.in_(list(task_ids)), Reconciliation.is_approved != False)  # noqa: E712
            .order_by(Reconciliation.created_at.desc()).all())
    for task_id, created_at, sha in rows:
        latest.setdefault(task_id, (_aware(created_at), sha))
    return latest


def compute_flags(db: Session, project_id: str, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """
    Runs on every Progress page load, so it reads everything in a fixed number of queries: one query per dependency
    made a project with a planned backlog (dozens of dependencies) take 20 s on a remote database and hold a pooled
    connection all that time.
    """
    now = now or datetime.now(timezone.utc)
    tasks = {t.id: t for t in db.query(Task).filter(Task.project_id == project_id).all()}
    edges = [(t, tasks[bid]) for t in tasks.values() if t.status != "DONE"
             for bid in _json_list(t.blocked_by) if bid in tasks and tasks[bid].status != "DONE"]
    blocker_ids = {b.id for _, b in edges}
    activity = _activity_by_task(db, blocker_ids)
    week_ago = (now - timedelta(days=7)).replace(tzinfo=None)
    undone_by_task: Dict[str, AIDecision] = {}
    if blocker_ids:
        for d in db.query(AIDecision).filter(AIDecision.kind == "COMMIT_MATCH", AIDecision.subject_id.in_(list(blocker_ids)),
                                             AIDecision.status == "UNDONE", AIDecision.resolved_at >= week_ago).all():
            undone_by_task.setdefault(d.subject_id, d)
    watched = {t.id for t, b in edges if _json_list(b.expected_paths)}
    matches_by_task: Dict[str, List[AIDecision]] = {}
    if watched:
        for d in db.query(AIDecision).filter(AIDecision.kind == "COMMIT_MATCH", AIDecision.subject_id.in_(list(watched)),
                                             AIDecision.created_at >= week_ago).all():
            matches_by_task.setdefault(d.subject_id, []).append(d)

    flags: List[Dict[str, Any]] = []
    for t, b in edges:
        base_sources = [{"type": "task", "id": t.id, "label": _label(t)},
                        {"type": "task", "id": b.id, "label": _label(b)}]

        last_at, last_sha = activity.get(b.id, (None, None))
        since = last_at or _aware(b.created_at) or now
        idle_days = (now - since).days
        if t.assigned_to and idle_days >= STALL_DAYS:
            sources = list(base_sources)
            if last_sha:
                sources.append({"type": "commit", "id": last_sha, "label": f"last matched commit {last_sha[:8]}"})
            flags.append({
                "signal": "STALLED_BLOCKER", "task": t, "blocker": b, "sources": sources,
                "summary": (f"{_label(t)} is blocked by {_label(b)} "
                            f"(no commits for {idle_days} days{', last: ' + last_sha[:8] if last_sha else ''})"),
                "value": min(1.0, idle_days / 14.0),
                "explanation": f"{idle_days} days since the blocker last had matched work; the blocked task is assigned",
            })

        undone = undone_by_task.get(b.id)
        if undone:
            flags.append({
                "signal": "BLOCKER_REOPENED", "task": t, "blocker": b,
                "sources": base_sources + [{"type": "decision", "id": undone.id, "label": "undone board move"}],
                "summary": f"{_label(b)} was moved back after an undo, so {_label(t)} may be waiting longer",
                "value": 1.0, "explanation": "A board move on the blocker was undone in the last 7 days",
            })

        blocker_paths = [p.strip("./").strip("/") for p in _json_list(b.expected_paths) if p]
        if blocker_paths:
            touched = sorted({f for d in matches_by_task.get(t.id, []) for f in (d.inputs or {}).get("changed_files", [])
                              if any(f == p or f.startswith(p + "/") for p in blocker_paths)})
            if touched:
                flags.append({
                    "signal": "WORKAROUND", "task": t, "blocker": b,
                    "sources": base_sources + [{"type": "diff", "file": f} for f in touched[:5]],
                    "summary": f"Work on {_label(t)} is touching {_label(b)}'s code area while it is still blocked",
                    "value": min(1.0, len(touched) / 5.0),
                    "explanation": f"{len(touched)} file(s) under the blocker's expected area changed in commits for the blocked task",
                })
    flags.sort(key=lambda f: -SEVERITY[f["signal"]])
    return flags


def refresh(db: Session, project_id: str) -> List[Dict[str, Any]]:
    """Upsert RISK_FLAG decisions for current flags; supersede pending flags that no longer apply."""
    flags = compute_flags(db, project_id)
    pending = {(d.subject_id, (d.output or {}).get("signal"), (d.output or {}).get("blocker_id")): d
               for d in db.query(AIDecision).filter(AIDecision.project_id == project_id, AIDecision.kind == "RISK_FLAG",
                                                    AIDecision.status == "PROPOSED").all()}
    dismissed = {(d.subject_id, (d.output or {}).get("signal"), (d.output or {}).get("blocker_id"))
                 for d in db.query(AIDecision).filter(AIDecision.project_id == project_id, AIDecision.kind == "RISK_FLAG",
                                                      AIDecision.status.in_(["REJECTED", "ACCEPTED"]),
                                                      AIDecision.resolved_at >= (datetime.now(timezone.utc) - timedelta(days=3)).replace(tzinfo=None)).all()}
    seen = set()
    out = []
    for f in flags:
        key = (f["task"].id, f["signal"], f["blocker"].id)
        seen.add(key)
        if key in dismissed:
            continue  # the PM acknowledged/dismissed it recently; don't nag
        sig = [signal(f["signal"].lower(), f["value"], None, f["explanation"])]
        output = {"summary": f["summary"], "signal": f["signal"], "blocker_id": f["blocker"].id,
                  "task_id": f["task"].id, "title": f["task"].title}
        d = pending.get(key)
        if d:
            d.sources, d.signals, d.output = f["sources"], sig, output
        else:
            d = decision_service.create(db, kind="RISK_FLAG", project_id=project_id, subject_type="TASK",
                                        subject_id=f["task"].id, sources=f["sources"], signals=sig, output=output,
                                        engine="DETERMINISTIC", status="PROPOSED")
        out.append({"decision_id": d.id, "signal": f["signal"], "summary": f["summary"], "task_id": f["task"].id,
                    "task_key": getattr(f["task"], "key", None), "blocker_id": f["blocker"].id,
                    "blocker_key": getattr(f["blocker"], "key", None), "sources": f["sources"]})
    for key, d in pending.items():
        if key not in seen:
            d.status, d.resolved_at = "SUPERSEDED", datetime.now(timezone.utc)
    db.commit()
    return out


def cited_pulse(db: Session, project_id: str, risks: List[Dict[str, Any]], radar: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Status summary built only from facts (§9.1). Each sentence lists the facts it is based on; nothing is free-form.
    """
    now = datetime.now(timezone.utc)
    week_ago = (now - timedelta(days=7)).replace(tzinfo=None)
    tasks = db.query(Task).filter(Task.project_id == project_id).all()
    done = [t for t in tasks if t.status == "DONE"]
    review = [t for t in tasks if t.status == "IN_REVIEW"]
    moved = (db.query(Reconciliation, Task).join(Task, Task.id == Reconciliation.task_id)
             .filter(Task.project_id == project_id, Reconciliation.created_at >= week_ago,
                     Reconciliation.is_approved == True).all())  # noqa: E712
    finished_week = [(r, t) for r, t in moved if r.new_status == "DONE"]
    pending = (db.query(Reconciliation, Task).join(Task, Task.id == Reconciliation.task_id)
               .filter(Task.project_id == project_id, Reconciliation.is_approved.is_(None)).all())

    def task_src(ts):
        return [{"type": "task", "id": t.id, "label": _label(t)} for t in ts[:8]]

    sentences: List[Dict[str, Any]] = []
    if not tasks:
        sentences.append({"text": "No tasks yet: add requirements documents to plan the backlog.", "sources": []})
    else:
        pct = round(100 * len(done) / len(tasks))
        sentences.append({"text": f"{len(done)} of {len(tasks)} tasks are done ({pct}%).", "sources": task_src(done)})
        if finished_week:
            sentences.append({
                "text": f"{len(finished_week)} task(s) reached Done this week.",
                "sources": [{"type": "task", "id": t.id, "label": _label(t)} for _, t in finished_week[:8]]
                + [{"type": "commit", "id": r.commit_sha, "label": r.commit_sha[:8]} for r, _ in finished_week[:8]],
            })
        if review:
            sentences.append({"text": f"{len(review)} in review.", "sources": task_src(review)})
        if pending:
            sentences.append({"text": f"{len(pending)} suggestion(s) are waiting for you in the Review Inbox.",
                              "sources": [{"type": "task", "id": t.id, "label": _label(t)} for _, t in pending[:8]]})
        if radar:
            sentences.append({"text": f"{len(radar)} dependency risk(s): {radar[0]['summary']}.",
                              "sources": radar[0]["sources"]})
        elif risks:
            sentences.append({"text": f"{len(risks)} task(s) flagged at risk (e.g. {risks[0]['task_title']}: {risks[0]['details']})",
                              "sources": [{"type": "task", "id": risks[0]["task_id"], "label": risks[0]["task_title"]}]})
    # Post-check (§9.1): drop any sentence that claims activity but cites nothing.
    sentences = [s for s in sentences if s["sources"] or s["text"].startswith(("No tasks", "0 of"))]
    return {"sentences": sentences, "text": " ".join(s["text"] for s in sentences), "method": "facts_only_v1"}
