"""Planning v2 API: understand -> timeline -> phases & features -> tasks -> schedule (docs/plan_planning_v2.md)."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.api.understanding import _active_job, _proposal, _scope
from app.models import TaskProposal
from app.services.planning_service import feature_dict, phase_dict, plan_dict, planning_service
from app.services.understanding_service import Scope

router = APIRouter(prefix="/planning", tags=["Planning"])

JOB_TYPES = {"understand": "PLAN_UNDERSTAND", "features": "PLAN_FEATURES", "tasks": "PLAN_TASKS"}


class ScopeBody(BaseModel):
    project_id: Optional[str] = None
    draft_id: Optional[str] = None


class GuidedBody(ScopeBody):
    # Optional, for "Plan again": what the last attempt missed, what to focus on.
    guidance: Optional[str] = Field(None, max_length=2000)


class TasksBody(GuidedBody):
    feature_ids: Optional[List[str]] = None


class AnswerItem(BaseModel):
    question: str = Field(..., max_length=300)
    answer: str = Field(..., max_length=1000)


class AnswersBody(ScopeBody):
    answers: List[AnswerItem] = Field(..., min_length=1, max_length=15)


class AdviceBody(ScopeBody):
    available_days: int = Field(..., ge=1, le=3660)
    phases: Optional[List[Dict[str, Any]]] = Field(None, max_length=12)


class BriefBody(ScopeBody):
    brief: Dict[str, Any] = Field(default_factory=dict)
    confirm: bool = False


class CloudBody(ScopeBody):
    allowed: bool


class PhaseItem(BaseModel):
    id: Optional[str] = None
    name: str
    goal: Optional[str] = None
    duration_days: Optional[int] = Field(None, ge=1, le=365)


class TimelineBody(ScopeBody):
    start_date: Optional[str] = None
    deadline: Optional[str] = None
    working_days: Optional[str] = Field(None, pattern="^[01]{7}$")
    hours_per_day: Optional[float] = Field(None, ge=1, le=12)
    holidays: Optional[List[str]] = None
    phases: Optional[List[PhaseItem]] = None
    confirm: bool = False


class PhasePatch(BaseModel):
    name: Optional[str] = None
    goal: Optional[str] = None
    duration_days: Optional[int] = Field(None, ge=1, le=365)


class FeaturePatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    user_value: Optional[str] = None
    priority: Optional[str] = Field(None, pattern="^(MUST|SHOULD|COULD)$")
    quality_notes: Optional[List[str]] = None
    phase_id: Optional[str] = None
    status: Optional[str] = Field(None, pattern="^(PROPOSED|REMOVED)$")


class FeatureCreate(ScopeBody):
    name: str = Field(..., min_length=2, max_length=200)
    description: Optional[str] = None
    phase_id: Optional[str] = None
    priority: Optional[str] = None


class TaskCreateBody(ScopeBody):
    feature_id: str
    title: str = Field(..., min_length=3, max_length=500)
    description: Optional[str] = None
    estimate_days: float = Field(1.0, gt=0, le=10)
    acceptance_criteria: List[str] = Field(default_factory=list)
    steps: List[str] = Field(default_factory=list)


class CommitBody(BaseModel):
    project_id: str


def _queue(db: Session, step: str, payload: Dict[str, Any], scope: Scope) -> JSONResponse:
    from app.services.job_worker import job_worker
    job_type = JOB_TYPES[step]
    running = _active_job(db, job_type, scope)
    if running:
        return JSONResponse(status_code=202, content={"status": "ALREADY_RUNNING", "job_id": running.id})
    job = job_worker.enqueue(db, job_type=job_type, payload=payload, project_id=scope.project_id)
    return JSONResponse(status_code=202, content={"status": "ACCEPTED", "job_id": job.id})


@router.get("")
def get_plan(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
             db: Session = Depends(get_db)):
    scope = _scope(project_id, draft_id)
    snap = planning_service.snapshot(db, scope)
    snap["active_jobs"] = {step: (j.id if (j := _active_job(db, jt, scope)) else None) for step, jt in JOB_TYPES.items()}
    return snap


@router.get("/readiness")
def readiness(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
              db: Session = Depends(get_db)):
    return planning_service.readiness(db, _scope(project_id, draft_id))


@router.post("/understand")
def understand(body: ScopeBody, db: Session = Depends(get_db)):
    scope = _scope(body.project_id, body.draft_id)
    planning_service.get_plan(db, scope)
    db.commit()
    return _queue(db, "understand", scope.fields(), scope)


@router.post("/pause")
def pause_plan_step(body: ScopeBody, db: Session = Depends(get_db)):
    """Pause/cancel any active planning background jobs for this scope."""
    scope = _scope(body.project_id, body.draft_id)
    cancelled_ids = []
    for step, jt in JOB_TYPES.items():
        job = _active_job(db, jt, scope)
        if job and job.status in ("QUEUED", "RUNNING"):
            job.status = "CANCELLED"
            job.progress_message = "Paused by user"
            job.finished_at = datetime.now(timezone.utc)
            cancelled_ids.append(job.id)
    if cancelled_ids:
        db.commit()
    return {"status": "PAUSED", "cancelled_jobs": cancelled_ids}


@router.put("/brief")
def update_brief(body: BriefBody, db: Session = Depends(get_db)):
    plan = planning_service.update_brief(db, _scope(body.project_id, body.draft_id), body.brief, body.confirm)
    return plan_dict(plan)


@router.post("/brief/answers")
def answer_questions(body: AnswersBody, db: Session = Depends(get_db)):
    """Answer questions the document left open; the brief is updated to match."""
    try:
        return planning_service.answer_questions(db, _scope(body.project_id, body.draft_id),
                                                 [a.model_dump() for a in body.answers])
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.post("/phases/advice")
def phase_advice(body: AdviceBody, db: Session = Depends(get_db)):
    """Suggested phase lengths (or phases, when there are none) that fit the working days available."""
    try:
        return planning_service.advise_phases(db, _scope(body.project_id, body.draft_id), body.available_days,
                                              body.phases)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get("/history")
def plan_history(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
                 db: Session = Depends(get_db)):
    return planning_service.history(db, _scope(project_id, draft_id))


@router.put("/cloud")
def set_cloud(body: CloudBody, db: Session = Depends(get_db)):
    plan = planning_service.set_cloud(db, _scope(body.project_id, body.draft_id), body.allowed)
    return plan_dict(plan)


@router.put("/timeline")
def update_timeline(body: TimelineBody, db: Session = Depends(get_db)):
    scope = _scope(body.project_id, body.draft_id)
    data = body.model_dump(exclude_unset=True)
    if body.phases is not None:
        data["phases"] = [p.model_dump() for p in body.phases]
    try:
        planning_service.update_timeline(db, scope, data)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return planning_service.snapshot(db, scope)


@router.patch("/phases/{phase_id}")
def patch_phase(phase_id: str, body: PhasePatch, db: Session = Depends(get_db)):
    try:
        phase = planning_service.update_phase(db, phase_id, body.model_dump(exclude_unset=True))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return phase_dict(phase)


@router.post("/features/generate")
def generate_features(body: GuidedBody, db: Session = Depends(get_db)):
    scope = _scope(body.project_id, body.draft_id)
    return _queue(db, "features", {**scope.fields(), "guidance": (body.guidance or "").strip() or None}, scope)


@router.post("/features")
def add_feature(body: FeatureCreate, db: Session = Depends(get_db)):
    try:
        f = planning_service.add_feature(db, _scope(body.project_id, body.draft_id), body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return feature_dict(f)


@router.patch("/features/{feature_id}")
def patch_feature(feature_id: str, body: FeaturePatch, db: Session = Depends(get_db)):
    try:
        f = planning_service.update_feature(db, feature_id, body.model_dump(exclude_unset=True))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return feature_dict(f)


@router.post("/tasks/generate")
def generate_tasks(body: TasksBody, db: Session = Depends(get_db)):
    scope = _scope(body.project_id, body.draft_id)
    return _queue(db, "tasks", {**scope.fields(), "feature_ids": body.feature_ids,
                                "guidance": (body.guidance or "").strip() or None}, scope)


@router.get("/tasks")
def list_plan_tasks(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
                    db: Session = Depends(get_db)):
    scope = _scope(project_id, draft_id)
    rows = scope.filter(db.query(TaskProposal), TaskProposal).filter(
        TaskProposal.status == "PROPOSED", TaskProposal.feature_id.isnot(None)).order_by(TaskProposal.ordinal).all()
    out = [_proposal(p) for p in rows]
    if scope.project_id:  # after launch, the plan's tasks live on the board
        import json
        from app.models import Task, User
        names = {u.id: u.name for u in db.query(User).all()}
        for t in db.query(Task).filter(Task.project_id == scope.project_id, Task.feature_id.isnot(None)) \
                .order_by(Task.planned_start, Task.sort_order).all():
            out.append({
                "id": t.id, "title": t.title, "description": t.description, "module": None,
                "requirement_keys": [], "acceptance_criteria": json.loads(t.acceptance_criteria or "[]"),
                "skill_tags": [], "expected_paths": [], "size": "M", "priority": t.priority, "target_role": "FULLSTACK",
                "depends_on": json.loads(t.blocked_by or "[]"), "split_rationale": None, "issues": [],
                "pm_added": False, "source": "BOARD", "assignee_ref": t.assigned_to,
                "assignee_name": names.get(t.assigned_to), "assignment_decision_id": None, "decision_id": None,
                "status": "COMMITTED", "task_id": t.id, "board_status": t.status, "feature_id": t.feature_id,
                "phase_id": t.phase_id, "estimate_days": t.estimate_days, "steps": json.loads(t.steps or "[]"),
                "planned_start": t.planned_start.isoformat() if t.planned_start else None,
                "planned_end": t.planned_end.isoformat() if t.planned_end else None,
            })
    return out


@router.post("/tasks")
def add_task(body: TaskCreateBody, db: Session = Depends(get_db)):
    try:
        p = planning_service.add_task(db, _scope(body.project_id, body.draft_id), body.model_dump())
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return _proposal(p)


@router.post("/schedule")
def run_schedule(body: ScopeBody, db: Session = Depends(get_db)):
    return planning_service.schedule(db, _scope(body.project_id, body.draft_id))


@router.post("/replan")
def replan(body: CommitBody, db: Session = Depends(get_db)):
    """Called when the board opens: moves overdue unfinished tasks forward once a day."""
    result = planning_service.replan_if_slipping(db, body.project_id)
    return {"replanned": bool(result), "schedule": result}


@router.post("/commit")
def commit(body: CommitBody, db: Session = Depends(get_db)):
    try:
        ids = planning_service.commit_to_board(db, body.project_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"created_tasks": len(ids), "task_ids": ids}
