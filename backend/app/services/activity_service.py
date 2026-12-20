import logging
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.models.activity_log import ActivityLog
from app.schemas.events import WipitEvent
from app.services.event_bus import event_bus

logger = logging.getLogger("wipit.activity_service")


def task_event_data(task: Any, **extra: Any) -> Dict[str, Any]:
    """
    Canonical payload for every task_* event. The frontend merges task events by `id`
    and reads `status`; `task_id` / `new_status` are kept as aliases for older consumers.
    """
    data: Dict[str, Any] = {
        "id": task.id,
        "task_id": task.id,
        "project_id": task.project_id,
        "repo_id": task.repo_id,
        "title": task.title,
        "status": task.status,
        "new_status": task.status,
        "priority": task.priority,
        "assigned_to": task.assigned_to,
    }
    data.update(extra)
    return data


class ActivityService:
    """
    Single entry point for every live event: each event is persisted to ActivityLog
    (audit trail + SSE replay via event_id) and then published on the EventBus with the
    same event_type, so replayed and live events are indistinguishable to the client.
    """

    @staticmethod
    def record(
        db: Session,
        event_type: str,
        entity_type: str,
        entity_id: str,
        project_id: Optional[str] = None,
        actor: str = "SYSTEM",
        data: Optional[Dict[str, Any]] = None,
        commit: bool = True,
    ) -> WipitEvent:
        """
        Record an event and publish it.

        commit=True  (default): commits immediately and publishes.
        commit=False: only adds + flushes the log row inside the caller's transaction and does
                      NOT publish; the caller must call `publish(event)` after its own commit.
                      Use this inside larger transactions so the log row is atomic with the change.
        """
        payload_data = data or {}
        log_entry = ActivityLog(
            project_id=project_id,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=str(entity_id),
            actor=actor,
            data=payload_data
        )
        db.add(log_entry)
        try:
            if commit:
                db.commit()
                db.refresh(log_entry)
            else:
                db.flush()
        except Exception as e:
            db.rollback()
            logger.error(f"Failed to record activity log: {e}")
            raise e

        event = WipitEvent(
            event_id=log_entry.event_id,
            project_id=project_id,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=str(entity_id),
            actor=actor,
            data=payload_data,
            timestamp=log_entry.created_at or datetime.now(timezone.utc)
        )

        if commit:
            ActivityService.publish(event)
        return event

    @staticmethod
    def publish(event: WipitEvent) -> None:
        """Publish an already-persisted event (see record(commit=False))."""
        event_bus.publish(
            event_type=event.event_type,
            data=event.model_dump(mode="json"),
            event_id=event.event_id
        )

    @staticmethod
    def publish_all(events: List[WipitEvent]) -> None:
        for event in events:
            ActivityService.publish(event)

    @staticmethod
    def get_events_since(
        db: Session,
        last_event_id: int,
        project_id: Optional[str] = None,
        limit: int = 100
    ) -> List[ActivityLog]:
        """Fetch activity events newer than last_event_id for SSE replay."""
        query = db.query(ActivityLog).filter(ActivityLog.event_id > last_event_id)
        if project_id:
            query = query.filter(
                (ActivityLog.project_id == project_id) | (ActivityLog.project_id.is_(None))
            )
        return query.order_by(ActivityLog.event_id.asc()).limit(limit).all()

    @staticmethod
    def get_activity_feed(
        db: Session,
        project_id: Optional[str] = None,
        before_event_id: Optional[int] = None,
        limit: int = 50
    ) -> List[ActivityLog]:
        """Fetch recent activity log history for UI activity feed."""
        query = db.query(ActivityLog)
        if project_id:
            query = query.filter(
                (ActivityLog.project_id == project_id) | (ActivityLog.project_id.is_(None))
            )
        if before_event_id is not None:
            query = query.filter(ActivityLog.event_id < before_event_id)
        return query.order_by(desc(ActivityLog.event_id)).limit(limit).all()


activity_service = ActivityService()
