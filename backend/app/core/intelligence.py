import json
import logging
from datetime import datetime, timezone, timedelta
from typing import List, Dict, Any, Optional
from sqlalchemy.orm import Session

from app.models import Task, Commit, Reconciliation, User, Project
from app.core.llm_client import OllamaClient

logger = logging.getLogger("wipit.intelligence")


def analyze_task_risks(
    db: Session,
    project_id: Optional[str] = None,
    stale_days: int = 3,
    ghost_days: int = 5
) -> List[Dict[str, Any]]:
    """
    Risk Radar (Pure Deterministic Heuristics):
    Detects delayed or stalled tasks without individual surveillance.
    Signals:
    - STALE: IN_REVIEW for > N days without any matching commits
    - ORPHANED_BLOCKER: Task in blocked_by list has no assignee
    - UNSTARTED_CRITICAL: CRITICAL/HIGH priority still in TO_DO
    - DEEP_CHAIN: Transitive dependency depth > 3
    - GHOST_DEV: Assigned developer has zero commits in the last N days
    """
    now = datetime.now(timezone.utc)
    stale_cutoff = now - timedelta(days=stale_days)
    ghost_cutoff = now - timedelta(days=ghost_days)

    task_query = db.query(Task)
    if project_id:
        task_query = task_query.filter(Task.project_id == project_id)
    all_tasks = task_query.all()
    tasks_by_id = {t.id: t for t in all_tasks}

    # Find active authors in past ghost_days
    recent_commits = db.query(Commit).filter(Commit.committed_at >= ghost_cutoff).all()
    active_author_emails = {c.author_email.lower() for c in recent_commits if c.author_email}

    # Transitive dependency depth helper
    def get_dep_depth(task_id: str, visited: set) -> int:
        if task_id in visited or task_id not in tasks_by_id:
            return 0
        visited.add(task_id)
        t = tasks_by_id[task_id]
        blocked_by = json.loads(t.blocked_by) if t.blocked_by else []
        if not blocked_by:
            return 0
        return 1 + max((get_dep_depth(bid, visited.copy()) for bid in blocked_by), default=0)

    risks = []

    today = now.date()
    for task in all_tasks:
        if task.status == "DONE":
            continue
        # Scheduled work that hasn't reached its start date isn't at risk yet.
        if getattr(task, "planned_start", None) and task.planned_start > today:
            continue

        # 0. Late against the plan
        planned_end = getattr(task, "planned_end", None)
        if planned_end and planned_end < today:
            late_days = (today - planned_end).days
            risks.append({
                "task_id": task.id,
                "task_title": task.title,
                "status": task.status,
                "priority": task.priority,
                "assigned_to": task.assigned_to,
                "assignee_name": task.assignee.name if task.assignee else "Unassigned",
                "risk_level": "RED" if late_days > 2 else "AMBER",
                "signal": "LATE",
                "badge": f"{late_days} day{'' if late_days == 1 else 's'} late",
                "details": f"Planned to finish on {planned_end.strftime('%a %d %b')} and isn't done yet.",
            })

        blocked_by_ids = json.loads(task.blocked_by) if task.blocked_by else []

        # 1. Stale Task
        if task.status == "IN_REVIEW":
            latest_recon = (
                db.query(Reconciliation)
                .filter(Reconciliation.task_id == task.id)
                .order_by(Reconciliation.created_at.desc())
                .first()
            )
            last_activity = latest_recon.created_at if latest_recon else task.updated_at
            if last_activity and last_activity.replace(tzinfo=timezone.utc if last_activity.tzinfo is None else last_activity.tzinfo) < stale_cutoff:
                days_stale = (now - last_activity.replace(tzinfo=timezone.utc if last_activity.tzinfo is None else last_activity.tzinfo)).days
                risks.append({
                    "task_id": task.id,
                    "task_title": task.title,
                    "status": task.status,
                    "priority": task.priority,
                    "assigned_to": task.assigned_to,
                    "assignee_name": task.assignee.name if task.assignee else "Unassigned",
                    "risk_level": "AMBER",
                    "signal": "STALE_TASK",
                    "badge": f"Stale: {days_stale}d no commits",
                    "details": f"In review for {days_stale} days with no new commits."
                })

        # 2. Orphaned Blocker
        for bid in blocked_by_ids:
            blocker_task = tasks_by_id.get(bid)
            if blocker_task and blocker_task.status != "DONE" and not blocker_task.assigned_to:
                risks.append({
                    "task_id": task.id,
                    "task_title": task.title,
                    "status": task.status,
                    "priority": task.priority,
                    "assigned_to": task.assigned_to,
                    "assignee_name": task.assignee.name if task.assignee else "Unassigned",
                    "risk_level": "RED",
                    "signal": "ORPHANED_BLOCKER",
                    "badge": f"Orphan Blocker: {blocker_task.title[:18]}...",
                    "details": f"Blocked by '{blocker_task.title}' which has no assigned owner."
                })
                break

        # 3. Unstarted Critical
        if task.priority in ["CRITICAL", "HIGH"] and task.status == "TO_DO":
            if task.created_at and task.created_at.replace(tzinfo=timezone.utc if task.created_at.tzinfo is None else task.created_at.tzinfo) < stale_cutoff:
                risks.append({
                    "task_id": task.id,
                    "task_title": task.title,
                    "status": task.status,
                    "priority": task.priority,
                    "assigned_to": task.assigned_to,
                    "assignee_name": task.assignee.name if task.assignee else "Unassigned",
                    "risk_level": "AMBER",
                    "signal": "UNSTARTED_CRITICAL",
                    "badge": f"{task.priority.title()} priority, not started",
                    "details": f"{task.priority} priority task has not been started yet."
                })

        # 4. Deep Dependency Chain
        depth = get_dep_depth(task.id, set())
        if depth >= 3:
            risks.append({
                "task_id": task.id,
                "task_title": task.title,
                "status": task.status,
                "priority": task.priority,
                "assigned_to": task.assigned_to,
                "assignee_name": task.assignee.name if task.assignee else "Unassigned",
                "risk_level": "AMBER",
                "signal": "DEEP_DEPENDENCY",
                "badge": f"Waits on {depth} tasks in a row",
                "details": f"Transitive blocker depth is {depth} levels deep."
            })

        # 5. Ghost Developer (Shielded: frames as blocker attribution, no individual velocity rankings)
        if task.assigned_to and task.assignee and task.assignee.email:
            email = task.assignee.email.lower()
            if email not in active_author_emails:
                risks.append({
                    "task_id": task.id,
                    "task_title": task.title,
                    "status": task.status,
                    "priority": task.priority,
                    "assigned_to": task.assigned_to,
                    "assignee_name": task.assignee.name,
                    "risk_level": "RED",
                    "signal": "GHOST_DEVELOPER",
                    "badge": f"No recent commits from {task.assignee.name}",
                    "details": f"Assignee {task.assignee.name} has no recorded commits across the repo in the last {ghost_days} days."
                })

    # improve02 §9.1: every flag cites the facts it is based on
    for r in risks:
        task = tasks_by_id.get(r["task_id"])
        r["sources"] = [{"type": "task", "id": r["task_id"], "label": f"{task.key} {task.title}" if task is not None and getattr(task, "key", None) else r["task_title"]}]
        if task is not None:
            for bid in (json.loads(task.blocked_by) if task.blocked_by else []):
                b = tasks_by_id.get(bid)
                if b is not None:
                    r["sources"].append({"type": "task", "id": b.id, "label": b.title})
    return risks


def generate_project_pulse(
    db: Session,
    project_id: Optional[str] = None,
    llm_client: Optional[OllamaClient] = None
) -> Dict[str, Any]:
    """
    Project Pulse — Status Summarization & Progress Intelligence.
    Adheres strictly to the Developer Shield:
    - Team-level aggregate completion only.
    - Zero per-developer velocity rankings or lines-of-code metrics.
    - Natural-language standup summary.
    """
    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)

    # 1. Project details
    proj = db.query(Project).filter(Project.id == project_id).first() if project_id else None
    proj_name = proj.name if proj else "Workspace Overview"

    # 2. Task metrics
    task_query = db.query(Task)
    if project_id:
        task_query = task_query.filter(Task.project_id == project_id)
    tasks = task_query.all()

    total_count = len(tasks)
    done_count = sum(1 for t in tasks if t.status == "DONE")
    in_review_count = sum(1 for t in tasks if t.status == "IN_REVIEW")
    to_do_count = sum(1 for t in tasks if t.status == "TO_DO")

    completion_pct = round((done_count / total_count * 100), 1) if total_count > 0 else 0.0

    # 3. Transitions this week
    recon_query = db.query(Reconciliation).filter(Reconciliation.created_at >= week_ago)
    if project_id:
        recon_query = recon_query.join(Task, Task.id == Reconciliation.task_id).filter(Task.project_id == project_id)
    recons_week = recon_query.all()

    auto_applied_count = sum(1 for r in recons_week if r.is_auto_applied and r.new_status == "DONE")
    pm_approved_count = sum(1 for r in recons_week if not r.is_auto_applied and r.is_approved and r.new_status == "DONE")
    reviews_flagged = sum(1 for r in recons_week if r.is_approved is None)

    # 4. Risks
    risks = analyze_task_risks(db, project_id=project_id)

    # 5. Status summary built only from cited facts (improve02 §9.1): no free-form model prose.
    radar: List[Dict[str, Any]] = []
    summary_sentences: List[Dict[str, Any]] = []
    if project_id:
        from app.services import radar_service
        radar = radar_service.refresh(db, project_id)
        pulse = radar_service.cited_pulse(db, project_id, risks, radar)
        summary_sentences = pulse["sentences"]
        standup_summary = pulse["text"]
    else:
        standup_summary = f"{done_count} of {total_count} tasks are done across all projects."

    return {
        "project_id": project_id,
        "project_name": proj_name,
        "total_tasks": total_count,
        "done_tasks": done_count,
        "in_progress_tasks": 0,  # no longer a status; kept for older clients
        "in_review_tasks": in_review_count,
        "to_do_tasks": to_do_count,
        "completion_percentage": completion_pct,
        "weekly_transitions": {
            "auto_applied_done": auto_applied_count,
            "pm_approved_done": pm_approved_count,
            "reviews_flagged": reviews_flagged,
            "total_events": len(recons_week)
        },
        "risks": risks,
        "dependency_radar": radar,
        "standup_summary": standup_summary,
        "summary_sentences": summary_sentences,
        "summary_method": "facts_only_v1",
        "updated_at": now.isoformat()
    }

