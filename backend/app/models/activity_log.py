import json
from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, Text, ForeignKey
from sqlalchemy.types import TypeDecorator
from app.database import Base


class JsonEncodedDict(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return "{}"
        if isinstance(value, str):
            return value
        return json.dumps(value, default=str)

    def process_result_value(self, value, dialect):
        if not value:
            return {}
        if isinstance(value, dict):
            return value
        try:
            return json.loads(value)
        except Exception:
            return {}


class ActivityLog(Base):
    __tablename__ = "activity_log"

    event_id = Column(Integer, primary_key=True, autoincrement=True)  # Monotonic -> SSE Last-Event-ID
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    event_type = Column(String(50), nullable=False)
    entity_type = Column(String(30), nullable=False)  # TASK | COMMIT | RECONCILIATION | PROJECT | MEMBER | JOB
    entity_id = Column(String(64), nullable=False)
    actor = Column(String(50), default="SYSTEM")  # SYSTEM | PM | user_id
    data = Column(JsonEncodedDict, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)

    @property
    def payload_dict(self):
        if isinstance(self.data, dict):
            return self.data
        if not self.data:
            return {}
        try:
            return json.loads(self.data)
        except Exception:
            return {}
