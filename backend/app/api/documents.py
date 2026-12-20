"""Document ingestion API (improve02 §5, §10)."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from starlette.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.ingestion.errors import LIMITS
from app.models import Document
from app.services.document_service import document_service

router = APIRouter(prefix="/documents", tags=["Documents"])


class SectionUpdate(BaseModel):
    included: bool


class ConfirmRequest(BaseModel):
    use_as: str = "REQUIREMENTS"   # REQUIREMENTS | CONTEXT
    actor: Optional[str] = None


def summary(doc: Document) -> Dict[str, Any]:
    stats = doc.stats or {}
    return {
        "id": doc.id,
        "project_id": doc.project_id,
        "draft_id": doc.draft_id,
        "filename": doc.filename,
        "source_kind": doc.source_kind,
        "detected_label": doc.detected_label,
        "size_bytes": doc.size_bytes,
        "status": doc.status,
        "classification": doc.classification,
        "category": doc.category,
        "use_as": doc.use_as,
        "rejection_code": doc.rejection_code,
        "rejection_message": doc.rejection_message,
        "stats": stats,
        "coverage": {
            "sections_total": stats.get("sections_total", 0),
            "sections_used": stats.get("sections_used", 0),
            "sections_skipped": stats.get("sections_skipped", []),
        },
        "injection_flags": doc.injection_flags or [],
        "decision_id": doc.decision_id,
        "job_id": doc.job_id,
        "created_at": doc.created_at,
    }


def report(doc: Document) -> Dict[str, Any]:
    out = summary(doc)
    out["sections"] = [
        {
            "id": s.id, "ordinal": s.ordinal, "heading": s.heading, "page_start": s.page_start,
            "page_end": s.page_end, "role": s.role, "included": s.included, "char_count": s.char_count,
            "text": s.text,
        }
        for s in doc.sections
    ]
    return out


@router.post("")
async def upload_document(
    file: Optional[UploadFile] = File(None),
    text: Optional[str] = Form(None),
    project_id: Optional[str] = Form(None),
    draft_id: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """
    Ingest a requirements document (upload or pasted text). Deterministic checks run immediately:
    unsupported, garbled, scanned, too-short or too-large input returns 422 with a specific code and message,
    and no AI model is called. Accepted documents return 202 and are classified in the background.
    """
    if not file and not (text and text.strip()):
        raise HTTPException(status_code=400, detail="Upload a file or paste text.")
    data = None
    filename = None
    if file:
        # Read at most one byte past the limit so huge uploads are rejected without loading them fully.
        data = await file.read(LIMITS["max_bytes"] + 1)
        filename = file.filename
    try:
        # Text extraction (PDF parsing) and the database writes are blocking work: run them in a worker thread
        # so one large upload doesn't stall every other request on the event loop.
        doc, rejection, duplicate = await run_in_threadpool(
            document_service.ingest,
            db, project_id=project_id, draft_id=draft_id, data=data, text=None if file else text, filename=filename,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    if rejection:
        return JSONResponse(status_code=422, content={"detail": {
            "code": rejection.code, "message": rejection.message, "actions": rejection.actions,
            "document_id": doc.id,
        }})
    payload = await run_in_threadpool(summary, doc)
    payload["duplicate"] = duplicate
    return JSONResponse(status_code=200 if duplicate else 202, content=jsonable(payload))


def jsonable(value):
    from fastapi.encoders import jsonable_encoder
    return jsonable_encoder(value)


@router.get("")
def list_documents(
    project_id: Optional[str] = Query(None),
    draft_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    if not project_id and not draft_id:
        raise HTTPException(status_code=400, detail="project_id or draft_id is required")
    query = db.query(Document)
    query = query.filter(Document.project_id == project_id) if project_id else query.filter(Document.draft_id == draft_id)
    return [summary(d) for d in query.order_by(Document.created_at.desc()).all()]


@router.get("/{document_id}")
def get_document(document_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return report(doc)


@router.patch("/{document_id}/sections/{section_id}")
def update_section(document_id: str, section_id: str, body: SectionUpdate, db: Session = Depends(get_db)):
    try:
        section = document_service.set_section_included(db, document_id, section_id, body.included)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"id": section.id, "included": section.included}


@router.post("/{document_id}/confirm")
def confirm_document(document_id: str, body: ConfirmRequest, db: Session = Depends(get_db)):
    try:
        doc = document_service.confirm(db, document_id, body.use_as, actor=body.actor)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e))
    return summary(doc)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(document_id: str, db: Session = Depends(get_db)):
    try:
        document_service.delete(db, document_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return None
