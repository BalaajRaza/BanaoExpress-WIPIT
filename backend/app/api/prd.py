import json
import logging
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Repository, Project
from app.schemas.prd import (
    PRDParseResponse,
    PRDCommitRequest,
    PRDCommitResponse,
    PRDTaskProposal
)
from app.core.prd_parser import PRDParser
from app.core.ingestion import IngestionRejected, inspect_text, inspect_upload
from app.services.prd_service import prd_service

logger = logging.getLogger("wipit.api.prd")
router = APIRouter(prefix="/repositories/{repo_id}/prd", tags=["PRD Ingestion"])
standalone_router = APIRouter(prefix="/prd", tags=["PRD Ingestion"])


def _guarded_text(data: Optional[bytes] = None, filename: Optional[str] = None, text: Optional[str] = None) -> str:
    """
    Run the deterministic ingestion guardrails (improve02 §5.2 steps 1-6) before any model call.
    Images, binaries, scanned PDFs, garbled or too-short input are rejected with a specific message.
    """
    try:
        inspected = inspect_upload(data, filename or "") if data is not None else inspect_text(text or "")
    except IngestionRejected as rejection:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": rejection.code, "message": rejection.message, "actions": rejection.actions},
        )
    return inspected.text


def _enqueue_parse_job(
    db: Session,
    *,
    text_content: str,
    fallback_title: str,
    archetype: Optional[str],
    intent: Optional[str],
    project_id: Optional[str],
    candidate_roster: Optional[list] = None,
) -> JSONResponse:
    """Queue a PARSE_PRD job and return 202 {job_id}; the client polls GET /jobs/{id} for the result (D8)."""
    from app.services.job_worker import job_worker

    job = job_worker.enqueue(
        db=db,
        job_type="PARSE_PRD",
        payload={
            "text_content": text_content,
            "fallback_title": fallback_title,
            "archetype": archetype,
            "intent": intent,
            "project_id": project_id,
            "candidate_roster": candidate_roster,
        },
        project_id=project_id,
    )
    return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content={"status": "ACCEPTED", "job_id": job.id})


@standalone_router.post("/parse", response_model=PRDParseResponse)
def parse_prd_standalone(
    file: Optional[UploadFile] = File(None),
    raw_text: Optional[str] = Form(None),
    document_title: Optional[str] = Form(None),
    archetype: Optional[str] = Form(None),
    intent: Optional[str] = Form(None),
    project_id: Optional[str] = Form(None),
    candidate_roster: Optional[str] = Form(None),
    mode: Optional[str] = Query(None, description="'async' queues a PARSE_PRD job and returns 202 {job_id}"),
    db: Session = Depends(get_db)
):
    """
    Ingest a Product Requirements Document or scaffold intent independently of an existing repository.
    Used during initial project onboarding wizard or standalone planning.
    """
    raw_text = raw_text if isinstance(raw_text, str) else None
    document_title = document_title if isinstance(document_title, str) else None
    archetype = archetype if isinstance(archetype, str) else None
    intent = intent if isinstance(intent, str) else None
    project_id = project_id if isinstance(project_id, str) else None
    candidate_roster = candidate_roster if isinstance(candidate_roster, str) else None

    text_content = ""
    fallback_title = document_title or "Project Backlog"

    if file:
        text_content = _guarded_text(data=file.file.read(), filename=file.filename)
        if not document_title and file.filename:
            fallback_title = file.filename.rsplit(".", 1)[0]
    elif raw_text:
        text_content = _guarded_text(text=raw_text)
    elif intent:
        text_content = intent.strip()
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either a document file, raw_text, or intent must be provided."
        )

    if not text_content and not intent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The provided document contains no readable text."
        )

    roster_list: Optional[List[Dict[str, Any]]] = None
    if candidate_roster:
        try:
            roster_list = json.loads(candidate_roster)
        except Exception as e:
            logger.warning(f"Could not parse candidate_roster JSON: {e}")

    if mode == "async":
        return _enqueue_parse_job(
            db, text_content=text_content, fallback_title=fallback_title, archetype=archetype,
            intent=intent, project_id=project_id, candidate_roster=roster_list,
        )

    result = prd_service.parse_prd(
        db=db,
        text_content=text_content,
        fallback_title=fallback_title,
        archetype=archetype,
        intent=intent,
        project_id=project_id,
        candidate_roster=roster_list,
        parser=PRDParser()
    )

    task_proposals = [PRDTaskProposal(**t) for t in result["tasks"]]

    return PRDParseResponse(
        project_name=result["project_name"],
        project_summary=result["project_summary"],
        detected_modules=result["detected_modules"],
        tasks=task_proposals
    )


@router.post("/parse", response_model=PRDParseResponse)
def parse_prd_document(
    repo_id: str,
    file: Optional[UploadFile] = File(None),
    raw_text: Optional[str] = Form(None),
    document_title: Optional[str] = Form(None),
    archetype: Optional[str] = Form(None),
    intent: Optional[str] = Form(None),
    project_id: Optional[str] = Form(None),
    mode: Optional[str] = Query(None, description="'async' queues a PARSE_PRD job and returns 202 {job_id}"),
    db: Session = Depends(get_db)
):
    """
    Ingest a Product Requirements Document (PDF, Markdown, or Plaintext)
    and deconstruct it into structured, role-assigned Kanban tasks using local AI.
    """
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repo_id}' not found."
        )

    # Sanitize Form parameters when function is called directly in tests
    raw_text = raw_text if isinstance(raw_text, str) else None
    document_title = document_title if isinstance(document_title, str) else None
    archetype = archetype if isinstance(archetype, str) else None
    intent = intent if isinstance(intent, str) else None
    project_id = project_id if isinstance(project_id, str) else None

    # Extract text from file or raw text input
    text_content = ""
    fallback_title = document_title or repo.name

    if file:
        text_content = _guarded_text(data=file.file.read(), filename=file.filename)
        if not document_title and file.filename:
            fallback_title = file.filename.rsplit(".", 1)[0]
    elif raw_text:
        text_content = _guarded_text(text=raw_text)
    elif intent:
        text_content = intent.strip()
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either a document file, raw_text, or intent must be provided."
        )

    if not text_content and not intent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The provided document contains no readable text."
        )

    # Find project_id if not explicitly provided
    resolved_proj_id = project_id
    if not resolved_proj_id:
        proj = db.query(Project).filter(Project.repo_id == repo_id).first()
        if proj:
            resolved_proj_id = proj.id

    if mode == "async":
        return _enqueue_parse_job(
            db, text_content=text_content, fallback_title=fallback_title, archetype=archetype,
            intent=intent, project_id=resolved_proj_id,
        )

    result = prd_service.parse_prd(
        db=db,
        text_content=text_content,
        fallback_title=fallback_title,
        archetype=archetype,
        intent=intent,
        project_id=resolved_proj_id,
        parser=PRDParser()
    )

    task_proposals = [PRDTaskProposal(**t) for t in result["tasks"]]

    return PRDParseResponse(
        project_name=result["project_name"],
        project_summary=result["project_summary"],
        detected_modules=result["detected_modules"],
        tasks=task_proposals
    )


@router.post("/commit", response_model=PRDCommitResponse)
def commit_prd_tasks(
    repo_id: str,
    payload: PRDCommitRequest,
    db: Session = Depends(get_db)
):
    """
    Commit approved PRD tasks into the SQLite database and compute vector embeddings
    for autonomous Git reconciliation.
    """
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Repository '{repo_id}' not found."
        )

    if not payload.tasks:
        return PRDCommitResponse(
            created_tasks_count=0,
            task_ids=[],
            message="No tasks to commit."
        )

    created_ids = prd_service.commit_tasks(
        db=db,
        repo_id=repo_id,
        project_id=payload.project_id,
        tasks=payload.tasks
    )

    return PRDCommitResponse(
        created_tasks_count=len(created_ids),
        task_ids=created_ids,
        message=f"Successfully generated and assigned {len(created_ids)} Kanban tasks from specification."
    )
