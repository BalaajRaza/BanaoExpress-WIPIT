import uuid
import json
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, Text, DateTime
from app.database import Base


class ProjectDraft(Base):
    __tablename__ = "project_drafts"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    current_step = Column(Integer, default=1, nullable=False)
    data = Column(Text, default="{}", nullable=False)
    created_by = Column(String(36), nullable=True)  # the user building this project
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    @property
    def draft_data(self):
        if not self.data:
            return {}
        try:
            return json.loads(self.data)
        except Exception:
            return {}
