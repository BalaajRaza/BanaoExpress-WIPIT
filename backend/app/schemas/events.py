from datetime import datetime, timezone
from typing import Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


class WipitEvent(BaseModel):
    event_id: Optional[int] = None
    project_id: Optional[str] = None
    event_type: str
    entity_type: str  # TASK | COMMIT | RECONCILIATION | PROJECT | MEMBER | JOB
    entity_id: str
    actor: str = "SYSTEM"
    data: Dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    model_config = ConfigDict(from_attributes=True)

    def to_sse_message(self) -> str:
        """Format event as Server-Sent Event text message."""
        import json
        event_dict = self.model_dump(mode="json")
        data_json = json.dumps(event_dict)
        msg_id = f"id: {self.event_id}\n" if self.event_id is not None else ""
        return f"{msg_id}event: {self.event_type}\ndata: {data_json}\n\n"


class ActivityResponse(BaseModel):
    event_id: int
    project_id: Optional[str]
    event_type: str
    entity_type: str
    entity_id: str
    actor: str
    data: Dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
