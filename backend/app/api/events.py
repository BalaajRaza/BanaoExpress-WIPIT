import json
import logging
from typing import Optional, AsyncGenerator
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from app.core import stream_tickets
from app.services.event_bus import event_bus
from app.services.activity_service import activity_service
from app.schemas.events import WipitEvent

logger = logging.getLogger("wipit.api.events")
router = APIRouter(prefix="/events", tags=["Events"])


def _allowed_projects(user_id: str) -> set:
    from app.core.access import accessible_project_ids
    from app.database import SessionLocal
    with SessionLocal() as s:
        return set(accessible_project_ids(s, user_id))


def _missed_events(last_event_id: int, project_id: Optional[str]) -> list:
    from app.database import SessionLocal
    with SessionLocal() as s:
        items = activity_service.get_events_since(db=s, last_event_id=last_event_id, project_id=project_id, limit=200)
        return [
            WipitEvent(
                event_id=item.event_id, project_id=item.project_id, event_type=item.event_type,
                entity_type=item.entity_type, entity_id=item.entity_id, actor=item.actor,
                data=item.data or {}, timestamp=item.created_at,
            )
            for item in items
        ]


async def sse_event_generator(
    last_event_id: Optional[int] = None,
    project_id: Optional[str] = None,
    user_id: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    SSE stream generator:
    1. Replays missed events from ActivityLog if last_event_id is specified.
    2. Streams live events from the EventBus, filtering by project_id if specified.

    The stream holds no database connection: it stays open as long as the tab does, so each lookup takes a
    short-lived session in a worker thread and gives it straight back.
    """
    # Signed in: only events of projects you belong to, plus notifications addressed to you.
    import time as _time
    state = {"allowed": None, "refreshed": 0.0}

    async def visible(payload: dict) -> bool:
        if user_id is None:
            return True
        if payload.get("event_type") == "notification" or payload.get("user_id"):
            return payload.get("user_id") == user_id
        if state["allowed"] is None or _time.monotonic() - state["refreshed"] > 30:
            state["allowed"] = await run_in_threadpool(_allowed_projects, user_id)
            state["refreshed"] = _time.monotonic()
        return payload.get("project_id") in state["allowed"]

    # 1. Connection ping
    yield "event: connected\ndata: {}\n\n"

    # 2. Replay missed events from database
    if last_event_id is not None and last_event_id > 0:
        for ev in await run_in_threadpool(_missed_events, last_event_id, project_id):
            if user_id and not await visible({"project_id": ev.project_id}):
                continue
            yield ev.to_sse_message()

    # 3. Stream real-time events from event_bus
    async for msg in event_bus.subscribe():
        if msg.startswith("event: connected"):
            continue  # Already emitted initial connection ping

        if msg.startswith(": heartbeat"):
            yield msg
            continue

        if user_id is not None:
            try:
                data_line = next((l for l in msg.split("\n") if l.startswith("data: ")), None)
                if data_line and not await visible(json.loads(data_line[6:])):
                    continue
            except Exception:
                continue

        # Optional client-side project filtering check
        if project_id:
            try:
                # Find data line in SSE text
                lines = msg.split("\n")
                data_line = next((l for l in lines if l.startswith("data: ")), None)
                if data_line:
                    payload = json.loads(data_line[6:])
                    event_proj = payload.get("project_id")
                    if event_proj and event_proj != project_id:
                        continue  # Skip events belonging exclusively to another project
            except Exception:
                pass

        yield msg


@router.post("/ticket")
async def stream_ticket(request: Request):
    """
    A one-time, short-lived ticket for opening /events/stream. Asked for with the normal Authorization header,
    so the sign-in token never goes into the stream's URL (or the access logs that record it).
    """
    user_id = getattr(request.state, "user_id", None)
    if not user_id:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return {"ticket": stream_tickets.issue(user_id), "expires_in": stream_tickets.TTL_SECONDS}


@router.get("/stream")
async def event_stream(
    request: Request,
    project_id: Optional[str] = None,
    last_event_id: Optional[int] = None,
):
    """
    Server-Sent Events (SSE) live push stream with Last-Event-ID replay and 15s heartbeats.
    """
    # Header Last-Event-ID takes precedence if present
    header_last_id = request.headers.get("last-event-id")
    effective_last_id = None
    if header_last_id and header_last_id.isdigit():
        effective_last_id = int(header_last_id)
    elif last_event_id is not None:
        effective_last_id = last_event_id

    return StreamingResponse(
        sse_event_generator(last_event_id=effective_last_id, project_id=project_id,
                            user_id=getattr(request.state, "user_id", None)),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )
