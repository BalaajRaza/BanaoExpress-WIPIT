import uuid
import json
from datetime import datetime, timezone
from sqlalchemy import Column, String, Text, Float, Integer, DateTime
from app.database import Base


class Job(Base):
    __tablename__ = "jobs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    job_type = Column(String(50), nullable=False)  # PROCESS_COMMIT | SCAN_REPO | PARSE_PRD | EMBED_TASKS | IMPORT_HISTORY | INFER_EXPERTISE
    project_id = Column(String(36), nullable=True, index=True)
    dedupe_key = Column(String(128), nullable=True, unique=True, index=True)
    payload = Column(Text, default="{}")  # JSON encoded string
    status = Column(String(20), default="QUEUED", index=True)  # QUEUED | RUNNING | SUCCEEDED | FAILED
    progress = Column(Float, default=0.0)
    progress_message = Column(String(255), nullable=True)
    result = Column(Text, nullable=True)  # JSON encoded string
    error = Column(Text, nullable=True)
    attempts = Column(Integer, default=0)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)

    @property
    def payload_data(self):
        if not self.payload:
            return {}
        try:
            return json.loads(self.payload)
        except Exception:
            return {}

    @property
    def result_data(self):
        if not self.result:
            return None
        try:
            return json.loads(self.result)
        except Exception:
            return None
