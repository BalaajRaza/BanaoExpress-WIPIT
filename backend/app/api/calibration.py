"""Calibration buckets and trust-level status (improve02 §4.3, §8.4)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Project
from app.services import calibration_service

router = APIRouter(prefix="/projects", tags=["Calibration & Trust"])


@router.get("/{project_id}/calibration/buckets")
def calibration_buckets(project_id: str, db: Session = Depends(get_db)):
    """Agreement rate per score bucket. A bucket is 'calibrated' only with >= 20 resolved decisions."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    proposal = calibration_service.refresh_trust_proposal(db, project)
    return {
        "buckets": calibration_service.buckets(db, project_id),
        "min_sample": calibration_service.MIN_SAMPLE,
        "trust": calibration_service.evaluate_trust(db, project),
        "trust_proposal_decision_id": proposal.id if proposal else None,
    }


@router.get("/{project_id}/dependency-radar")
def dependency_radar(project_id: str, db: Session = Depends(get_db)):
    """Blockers with citations (improve02 §9.2). Each item links to a RISK_FLAG decision for the Why panel."""
    from app.services import radar_service
    if not db.query(Project).filter(Project.id == project_id).first():
        raise HTTPException(status_code=404, detail="Project not found")
    return radar_service.refresh(db, project_id)
