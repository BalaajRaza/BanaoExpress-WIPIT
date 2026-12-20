import json
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Task, Reconciliation, Commit
from app.schemas.task import TaskCreate, TaskUpdate, TaskStatusUpdate, TaskResponse
from app.services.task_service import TaskService
from app.services.activity_service import activity_service, task_event_data

router = APIRouter(prefix="/tasks", tags=["Tasks"])
task_service = TaskService()


def format_task_response(task: Task) -> TaskResponse:
    crit = json.loads(task.acceptance_criteria) if task.acceptance_criteria else []
    blocked_by = json.loads(task.blocked_by) if getattr(task, "blocked_by", None) else []
    blocks = json.loads(task.blocks) if getattr(task, "blocks", None) else []
    resp = TaskResponse(
        id=task.id,
        key=getattr(task, "key", None),
        project_id=task.project_id,
        repo_id=task.repo_id,
        title=task.title,
        description=task.description,
        acceptance_criteria=crit,
        status=task.status,
        assigned_to=task.assigned_to,
        priority=task.priority,
        sort_order=task.sort_order,
        blocked_by=blocked_by,
        blocks=blocks,
        phase_id=getattr(task, "phase_id", None),
        feature_id=getattr(task, "feature_id", None),
        estimate_days=getattr(task, "estimate_days", None),
        steps=json.loads(task.steps) if getattr(task, "steps", None) else [],
        planned_start=getattr(task, "planned_start", None),
        planned_end=getattr(task, "planned_end", None),
        created_at=task.created_at,
        updated_at=task.updated_at
    )
    return resp


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(task_in: TaskCreate, db: Session = Depends(get_db)):
    """Create a new task and compute its vector embedding."""
    try:
        task = task_service.create_task(db, task_in)
        activity_service.record(db, "task_created", "TASK", task.id, project_id=task.project_id, actor="PM", data=task_event_data(task))
        return format_task_response(task)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("", response_model=List[TaskResponse])
def list_tasks(
    repo_id: Optional[str] = Query(None, description="Filter by repository ID"),
    project_id: Optional[str] = Query(None, description="Filter by project ID"),
    status: Optional[str] = Query(None, description="Filter by status"),
    assigned_to: Optional[str] = Query(None, description="Filter by user ID"),
    db: Session = Depends(get_db)
):
    """List tasks matching query filters."""
    r_id = repo_id if isinstance(repo_id, str) else None
    p_id = project_id if isinstance(project_id, str) else None
    s = status if isinstance(status, str) else None
    a = assigned_to if isinstance(assigned_to, str) else None
    tasks = task_service.list_tasks(db, repo_id=r_id, project_id=p_id, status=s, assigned_to=a)
    return [format_task_response(t) for t in tasks]


def _criteria_evidence(db: Session, task: Task) -> List[Dict[str, Any]]:
    """
    Per acceptance criterion: which commits addressed it (improve02 §8.3). Evidence from matches the PM
    rejected or undid is marked as discounted so the panel never overstates progress.
    """
    from app.models import AIDecision, TaskCriteriaEvidence

    criteria = json.loads(task.acceptance_criteria) if task.acceptance_criteria else []
    rows = (db.query(TaskCriteriaEvidence, AIDecision.status)
            .outerjoin(AIDecision, AIDecision.id == TaskCriteriaEvidence.decision_id)
            .filter(TaskCriteriaEvidence.task_id == task.id)
            .order_by(TaskCriteriaEvidence.created_at.asc()).all())
    out = []
    for index, criterion in enumerate(criteria):
        evidence = [
            {
                "commit_sha": ev.commit_sha, "verdict": ev.verdict, "file": ev.file, "hunk_header": ev.hunk_header,
                "decision_id": ev.decision_id, "created_at": ev.created_at,
                "discounted": status in ("REJECTED", "UNDONE", "SUPERSEDED"),
            }
            for ev, status in rows if ev.criterion_index == index
        ]
        counted = [e for e in evidence if not e["discounted"]]
        state = ("ADDRESSED" if any(e["verdict"] == "ADDRESSED" for e in counted)
                 else "PARTIAL" if counted else "NO_EVIDENCE")
        out.append({"index": index, "criterion": criterion, "state": state, "evidence": evidence})
    return out


@router.get("/{task_id}")
def get_task(task_id: str, db: Session = Depends(get_db)):
    """Get task details including linked commit history and audit trail."""
    task = task_service.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    task_resp = format_task_response(task).model_dump()

    # Attach audit trail
    recons = (
        db.query(Reconciliation)
        .filter(Reconciliation.task_id == task_id)
        .order_by(Reconciliation.created_at.desc())
        .all()
    )

    audit_trail = []
    for r in recons:
        commit = db.query(Commit).filter(Commit.sha == r.commit_sha).first()
        evidence = json.loads(r.evidence_json) if getattr(r, "evidence_json", None) else {}
        audit_trail.append({
            "reconciliation_id": r.id,
            "decision_id": getattr(r, "decision_id", None),
            "commit_sha": r.commit_sha,
            "commit_message": commit.message if commit else None,
            "commit_author": commit.author_name if commit else None,
            "previous_status": r.previous_status,
            "new_status": r.new_status,
            "confidence_score": r.confidence_score,
            "stage1_score": getattr(r, "stage1_score", 0.0) or 0.0,
            "reasoning": r.reasoning,
            "is_auto_applied": r.is_auto_applied,
            "is_approved": r.is_approved,
            "evidence": evidence,
            "timestamp": r.created_at
        })

    task_resp["audit_trail"] = audit_trail
    task_resp["criteria_evidence"] = _criteria_evidence(db, task)
    return task_resp


@router.put("/{task_id}", response_model=TaskResponse)
def update_task(task_id: str, task_in: TaskUpdate, db: Session = Depends(get_db)):
    """Update task details."""
    try:
        task = task_service.update_task(db, task_id, task_in)
        activity_service.record(db, "task_updated", "TASK", task.id, project_id=task.project_id, actor="PM", data=task_event_data(task, source="EDIT"))
        return format_task_response(task)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.patch("/{task_id}/status", response_model=TaskResponse)
def update_task_status(task_id: str, status_in: TaskStatusUpdate, db: Session = Depends(get_db)):
    """Manually update task status (PM drag-and-drop or override)."""
    try:
        task = task_service.update_status(db, task_id, status_in.status)
        activity_service.record(
            db, "task_updated", "TASK", task.id, project_id=task.project_id, actor="PM",
            data=task_event_data(task, reason=status_in.reason, source="MANUAL_MOVE"),
        )
        return format_task_response(task)
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))


@router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(task_id: str, db: Session = Depends(get_db)):
    """Delete a task."""
    task = task_service.get_task(db, task_id)
    project_id = task.project_id if task else None
    success = task_service.delete_task(db, task_id)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    activity_service.record(db, "task_deleted", "TASK", task_id, project_id=project_id, actor="PM", data={"id": task_id, "task_id": task_id, "project_id": project_id})
    return None


@router.post("/bulk", response_model=List[TaskResponse], status_code=status.HTTP_201_CREATED)
def bulk_create_tasks(tasks_in: List[TaskCreate], db: Session = Depends(get_db)):
    """Bulk create multiple tasks."""
    results = []
    for t_in in tasks_in:
        t = task_service.create_task(db, t_in)
        activity_service.record(db, "task_created", "TASK", t.id, project_id=t.project_id, actor="PM", data=task_event_data(t))
        results.append(format_task_response(t))
    return results


@router.post("/{task_id}/undo")
def undo_task_transition(
    task_id: str,
    db: Session = Depends(get_db)
):
    """Roll back the latest transition on a task to its prior status."""
    from app.services.reconciliation_service import ReconciliationService
    recon_service = ReconciliationService()
    try:
        res = recon_service.undo_latest_task_transition(db, task_id)
        return res
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
