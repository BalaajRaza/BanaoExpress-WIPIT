from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.activity_service import activity_service
from app.schemas.events import ActivityResponse

router = APIRouter(prefix="/activity", tags=["Activity"])


@router.get("", response_model=List[ActivityResponse])
def get_activity_log(
    project_id: Optional[str] = Query(None),
    before_event_id: Optional[int] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db)
):
    """Retrieve activity log feed for a project or overall system."""
    target_project_id = project_id if isinstance(project_id, str) and project_id else None
    target_before_id = int(before_event_id) if isinstance(before_event_id, (int, str)) and str(before_event_id).isdigit() else None
    safe_limit = int(limit) if isinstance(limit, (int, str)) and str(limit).isdigit() else 50

    entries = activity_service.get_activity_feed(
        db=db,
        project_id=target_project_id,
        before_event_id=target_before_id,
        limit=safe_limit
    )
    from app.core.access import accessible_project_ids, current_user_id
    me = current_user_id()
    if me and not target_project_id:  # only activity from projects you manage
        allowed = accessible_project_ids(db, me, manage_only=True)
        entries = [e for e in entries if getattr(e, "project_id", None) in allowed]
    return entries
