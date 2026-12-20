"""Two-pass understanding API: requirements, open questions, task proposals, coverage (improve02 §6, §10)."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import AIDecision, OpenQuestion, Requirement, TaskProposal
from app.services.decision_service import decision_service
from app.services.understanding_service import Scope, understanding_service

router = APIRouter(tags=["Requirements & Backlog"])


class ScopeBody(BaseModel):
    project_id: Optional[str] = None
    draft_id: Optional[str] = None


class DecomposeBody(ScopeBody):
    requirement_keys: Optional[List[str]] = None


class RequirementPatch(BaseModel):
    status: Optional[str] = Field(None, pattern="^(CONFIRMED|REJECTED|PROPOSED)$")
    statement: Optional[str] = None
    module: Optional[str] = None
    kind: Optional[str] = Field(None, pattern="^(FUNCTIONAL|NON_FUNCTIONAL|CONSTRAINT|ASSUMPTION)$")
    priority_hint: Optional[str] = Field(None, pattern="^(MUST|SHOULD|COULD|UNSPECIFIED)$")
    actor: Optional[str] = None


class QuestionPatch(BaseModel):
    status: str = Field(..., pattern="^(OPEN|ANSWERED|DISMISSED)$")
    answer: Optional[str] = None
    actor: Optional[str] = None


class ProposalPatch(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    acceptance_criteria: Optional[List[str]] = None
    priority: Optional[str] = Field(None, pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    size: Optional[str] = Field(None, pattern="^(S|M|L)$")
    requirement_keys: Optional[List[str]] = None
    pm_added: Optional[bool] = None
    status: Optional[str] = Field(None, pattern="^(PROPOSED|REJECTED)$")
    assignee_ref: Optional[str] = None
    assignee_name: Optional[str] = None
    clear_assignee: bool = False
    estimate_days: Optional[float] = Field(None, gt=0, le=10)
    steps: Optional[List[str]] = None


class ProposalCreate(ScopeBody):
    title: str = Field(..., min_length=3, max_length=500)
    description: Optional[str] = None
    acceptance_criteria: List[str] = Field(default_factory=list)
    requirement_keys: List[str] = Field(default_factory=list)
    priority: str = "MEDIUM"


class CommitBody(BaseModel):
    project_id: str


def _scope(project_id: Optional[str], draft_id: Optional[str]) -> Scope:
    try:
        return Scope(project_id=project_id, draft_id=draft_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


def _req(r: Requirement) -> Dict[str, Any]:
    return {
        "id": r.id, "key": r.key, "statement": r.statement, "kind": r.kind, "priority_hint": r.priority_hint,
        "module": r.module, "status": r.status, "merged_into_id": r.merged_into_id,
        "document_id": r.document_id, "section_id": r.section_id, "quote": r.quote,
        "verification": r.verification, "verification_ratio": r.verification_ratio,
        "matched_span": r.matched_span, "source_role": r.source_role, "extra_citations": r.extra_citations or [],
        "decision_id": r.decision_id,
    }


def _question(q: OpenQuestion) -> Dict[str, Any]:
    return {"id": q.id, "text": q.text, "why_it_matters": q.why_it_matters, "severity": q.severity,
            "status": q.status, "answer": q.answer, "document_id": q.document_id, "section_id": q.section_id,
            "decision_id": q.decision_id}


def _proposal(p: TaskProposal) -> Dict[str, Any]:
    return {
        "id": p.id, "title": p.title, "description": p.description, "module": p.module,
        "requirement_keys": p.requirement_keys or [], "acceptance_criteria": p.acceptance_criteria or [],
        "skill_tags": p.skill_tags or [], "expected_paths": p.expected_paths or [], "size": p.size,
        "priority": p.priority, "target_role": p.target_role, "depends_on": p.depends_on or [],
        "split_rationale": p.split_rationale, "issues": p.issues or [], "pm_added": bool(p.pm_added),
        "source": p.source, "assignee_ref": p.assignee_ref, "assignee_name": p.assignee_name,
        "assignment_decision_id": p.assignment_decision_id, "decision_id": p.decision_id,
        "status": p.status, "task_id": p.task_id,
        "feature_id": p.feature_id, "phase_id": p.phase_id, "estimate_days": p.estimate_days,
        "steps": p.steps or [], "planned_start": p.planned_start.isoformat() if p.planned_start else None,
        "planned_end": p.planned_end.isoformat() if p.planned_end else None,
    }


def _active_job(db: Session, job_type: str, scope: Scope):
    """A QUEUED/RUNNING job of this type for this scope (so the UI can re-attach instead of starting another)."""
    import json as _json
    from app.models import Job
    jobs = (db.query(Job).filter(Job.job_type == job_type, Job.status.in_(["QUEUED", "RUNNING"]))
            .order_by(Job.created_at.desc()).all())
    for job in jobs:
        try:
            payload = _json.loads(job.payload or "{}")
        except (TypeError, ValueError):
            continue
        if payload.get("project_id") == scope.project_id and payload.get("draft_id") == scope.draft_id:
            return job
    return None


def _job(db: Session, job_type: str, payload: Dict[str, Any], project_id: Optional[str]) -> JSONResponse:
    from app.services.job_worker import job_worker
    scope = Scope(project_id=payload.get("project_id"), draft_id=payload.get("draft_id"))
    running = _active_job(db, job_type, scope)
    if running:  # never start a duplicate run for the same scope
        return JSONResponse(status_code=202, content={"status": "ALREADY_RUNNING", "job_id": running.id})
    job = job_worker.enqueue(db, job_type=job_type, payload=payload, project_id=project_id)
    return JSONResponse(status_code=202, content={"status": "ACCEPTED", "job_id": job.id})


@router.get("/understanding/status")
def understanding_status(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
                         db: Session = Depends(get_db)):
    """What exists for a scope and which long jobs are still running (lets the UI resume after navigating away)."""
    from app.models import Document
    scope = _scope(project_id, draft_id)
    docs = scope.filter(db.query(Document), Document).filter(Document.status != "REJECTED").all()
    extract = _active_job(db, "EXTRACT_REQUIREMENTS", scope)
    decompose = _active_job(db, "DECOMPOSE_BACKLOG", scope)
    return {
        "documents": len(docs),
        "documents_ready": sum(1 for d in docs if d.status == "ACCEPTED"),
        "requirements": scope.filter(db.query(Requirement), Requirement).filter(Requirement.status != "MERGED").count(),
        "confirmed_requirements": scope.filter(db.query(Requirement), Requirement).filter(
            Requirement.status == "CONFIRMED").count(),
        "proposals": scope.filter(db.query(TaskProposal), TaskProposal).filter(TaskProposal.status != "REJECTED").count(),
        "active_jobs": {
            "extract": extract.id if extract else None,
            "decompose": decompose.id if decompose else None,
        },
        "ai": _document_ai_status(db, scope),
    }


def _document_ai_status(db: Session, scope: Scope) -> Dict[str, Any]:
    """Which model will read documents for this scope, so the UI can explain slow or rule-based results.
    cloud_provider: a cloud model configured with a key and routed for document work (None if there is none)."""
    from app.core.ai import get_router
    from app.services.document_service import consent_for_scope
    cloud, local = None, None
    try:
        router = get_router()
        for name in router.route("req_extract"):
            provider = router.providers[name]
            caps = provider.caps()
            if caps.is_local:
                local = local or {"name": name, "model": caps.model}
            elif cloud is None and provider.is_available():
                cloud = {"name": name, "model": caps.model}
    except Exception:  # status must never fail because of provider introspection
        pass
    consent = consent_for_scope(db, scope.project_id, scope.draft_id)
    return {
        "cloud_provider": cloud,
        "local_provider": local,
        "cloud_documents_allowed": bool(consent.get("cloud_documents_allowed")),
    }


# ----------------------------------------------------------------------------- Pass A

@router.post("/requirements/extract")
def extract(body: ScopeBody, db: Session = Depends(get_db)):
    """Queue Pass A (requirements + open questions) for all accepted documents in scope."""
    scope = _scope(body.project_id, body.draft_id)
    return _job(db, "EXTRACT_REQUIREMENTS", scope.fields(), scope.project_id)


@router.get("/requirements")
def list_requirements(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
                      db: Session = Depends(get_db)):
    scope = _scope(project_id, draft_id)
    reqs = scope.filter(db.query(Requirement), Requirement).all()
    reqs.sort(key=lambda r: int(r.key.split("-")[1]) if r.key.split("-")[-1].isdigit() else 0)
    counts = {"VERIFIED": 0, "VERIFIED_FUZZY": 0, "UNVERIFIED": 0}
    for r in reqs:
        if r.status != "MERGED":
            counts[r.verification] = counts.get(r.verification, 0) + 1
    return {"requirements": [_req(r) for r in reqs], "verification_counts": counts}


@router.patch("/requirements/{requirement_id}")
def patch_requirement(requirement_id: str, body: RequirementPatch, db: Session = Depends(get_db)):
    try:
        req = understanding_service.update_requirement(db, requirement_id, body.model_dump(exclude_unset=True),
                                                       actor=body.actor)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _req(req)


@router.post("/requirements/confirm-verified")
def confirm_verified(body: ScopeBody, db: Session = Depends(get_db)):
    """Checkpoint A one-click: confirm every proposed requirement whose quote was verified."""
    count = understanding_service.confirm_verified(db, _scope(body.project_id, body.draft_id))
    return {"confirmed": count}


@router.post("/requirements/{requirement_id}/unmerge")
def unmerge(requirement_id: str, db: Session = Depends(get_db)):
    try:
        return _req(understanding_service.unmerge(db, requirement_id))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/open-questions")
def list_questions(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
                   db: Session = Depends(get_db)):
    scope = _scope(project_id, draft_id)
    order = {"BLOCKING": 0, "IMPORTANT": 1, "MINOR": 2}
    questions = sorted(scope.filter(db.query(OpenQuestion), OpenQuestion).all(),
                       key=lambda q: (q.status != "OPEN", order.get(q.severity, 3)))
    return [_question(q) for q in questions]


@router.patch("/open-questions/{question_id}")
def patch_question(question_id: str, body: QuestionPatch, db: Session = Depends(get_db)):
    try:
        return _question(understanding_service.update_question(db, question_id, body.status, body.answer, body.actor))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# ----------------------------------------------------------------------------- Pass B

@router.post("/backlog/decompose")
def decompose(body: DecomposeBody, db: Session = Depends(get_db)):
    """Queue Pass B. With requirement_keys, generates tasks only for those (e.g. uncovered requirements)."""
    scope = _scope(body.project_id, body.draft_id)
    return _job(db, "DECOMPOSE_BACKLOG", {**scope.fields(), "requirement_keys": body.requirement_keys},
                scope.project_id)


@router.get("/backlog/proposals")
def list_proposals(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
                   db: Session = Depends(get_db)):
    scope = _scope(project_id, draft_id)
    proposals = scope.filter(db.query(TaskProposal), TaskProposal).order_by(TaskProposal.ordinal).all()
    return [_proposal(p) for p in proposals]


@router.post("/backlog/proposals")
def create_proposal(body: ProposalCreate, db: Session = Depends(get_db)):
    """A PM-added task (allowed without a requirement link; shown as 'PM-added')."""
    scope = _scope(body.project_id, body.draft_id)
    count = scope.filter(db.query(TaskProposal), TaskProposal).count()
    p = TaskProposal(title=body.title, description=body.description, acceptance_criteria=body.acceptance_criteria,
                     requirement_keys=body.requirement_keys, priority=body.priority, pm_added=True, source="MANUAL",
                     ordinal=count, **scope.fields())
    db.add(p)
    db.commit()
    db.refresh(p)
    return _proposal(p)


@router.patch("/backlog/proposals/{proposal_id}")
def patch_proposal(proposal_id: str, body: ProposalPatch, db: Session = Depends(get_db)):
    p = db.query(TaskProposal).filter(TaskProposal.id == proposal_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Proposal not found")
    if p.status == "COMMITTED":
        raise HTTPException(status_code=409, detail="This task was already committed to the board.")
    changes = body.model_dump(exclude_unset=True)
    edited_fields = {}
    for field in ("title", "description", "acceptance_criteria", "priority", "size", "requirement_keys",
                  "pm_added", "status"):
        if field in changes and changes[field] is not None:
            setattr(p, field, changes[field])
            edited_fields[field] = changes[field]
    if "requirement_keys" in changes:
        p.issues = [i for i in (p.issues or []) if "untraced" not in i.lower()]
    if body.clear_assignee or "assignee_ref" in changes:
        new_ref = None if body.clear_assignee else changes.get("assignee_ref")
        if p.assignment_decision_id:
            decision = db.query(AIDecision).filter(AIDecision.id == p.assignment_decision_id).first()
            if decision and decision.status == "PROPOSED":
                same = new_ref == (decision.output or {}).get("assignee_ref")
                decision_service.mark(db, decision, "ACCEPT" if same else "EDIT",
                                      edited_output=None if same else {"assignee_ref": new_ref})
        p.assignee_ref = new_ref
        p.assignee_name = None if body.clear_assignee else changes.get("assignee_name", p.assignee_name)
    if p.decision_id and edited_fields and "status" not in edited_fields:
        decision = db.query(AIDecision).filter(AIDecision.id == p.decision_id).first()
        if decision and decision.status == "PROPOSED":
            decision_service.mark(db, decision, "EDIT", edited_output=edited_fields)
    if edited_fields.get("status") == "REJECTED" and p.decision_id:
        decision = db.query(AIDecision).filter(AIDecision.id == p.decision_id).first()
        if decision and decision.status == "PROPOSED":
            decision_service.mark(db, decision, "REJECT")
    if changes.get("estimate_days") is not None:
        from app.services.planning_service import _snap_estimate
        p.estimate_days = _snap_estimate(float(changes["estimate_days"]))[0]
        p.size = "S" if p.estimate_days <= 1 else ("M" if p.estimate_days <= 2 else "L")
    if changes.get("steps") is not None:
        p.steps = [s for s in changes["steps"] if str(s).strip()]
    db.commit()
    if p.feature_id and ({"estimate_days", "status", "assignee_ref"} & set(changes) or body.clear_assignee):
        from app.services.planning_service import planning_service
        planning_service.schedule(db, Scope(project_id=p.project_id) if p.project_id else Scope(draft_id=p.draft_id))
    db.refresh(p)
    return _proposal(p)


@router.get("/backlog/members")
def backlog_members(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
                    db: Session = Depends(get_db)):
    """The people owners are suggested from: project members, or the onboarding roster for a draft.
    The owner picker uses this same list, so it never offers someone the suggestions ignore."""
    scope = _scope(project_id, draft_id)
    return [{"ref": m.ref, "name": m.name, "role": m.role} for m in understanding_service.members(db, scope)]


@router.post("/backlog/proposals/suggest-owners")
def suggest_owners(body: ScopeBody, db: Session = Depends(get_db)):
    """Re-suggest owners after the team changed. Planned tasks are kept; owners a person chose are kept."""
    scope = _scope(body.project_id, body.draft_id)
    return understanding_service.resuggest_owners(db, scope)


@router.post("/backlog/proposals/accept-assignments")
def accept_assignments(body: ScopeBody, db: Session = Depends(get_db)):
    """Bulk 'Accept all suggestions' for proposed assignees."""
    scope = _scope(body.project_id, body.draft_id)
    proposals = scope.filter(db.query(TaskProposal), TaskProposal).filter(TaskProposal.status == "PROPOSED").all()
    accepted = 0
    for p in proposals:
        decision = db.query(AIDecision).filter(AIDecision.id == p.assignment_decision_id).first() \
            if p.assignment_decision_id else None
        if decision and decision.status == "PROPOSED" and p.assignee_ref:
            decision_service.mark(db, decision, "ACCEPT")
            accepted += 1
    db.commit()
    return {"accepted": accepted}


@router.get("/coverage")
def coverage(project_id: Optional[str] = Query(None), draft_id: Optional[str] = Query(None),
             db: Session = Depends(get_db)):
    return understanding_service.coverage(db, _scope(project_id, draft_id))


@router.post("/backlog/commit")
def commit_backlog(body: CommitBody, db: Session = Depends(get_db)):
    """Create board tasks from reviewed proposals (existing projects). Blocked until coverage gates pass."""
    try:
        ids = understanding_service.commit_backlog(db, body.project_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return {"created_tasks": len(ids), "task_ids": ids}
