import os
import json
import logging
from logging.handlers import RotatingFileHandler
from datetime import datetime, timezone
from pathlib import Path


class JsonLogFormatter(logging.Formatter):
    """Formats log records as structured JSON Lines for machine analysis and auditing."""

    def format(self, record: logging.LogRecord) -> str:
        log_obj = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Include custom context attributes if present
        for field in ("project_id", "commit_sha", "job_id", "task_id"):
            val = getattr(record, field, None)
            if val is not None:
                log_obj[field] = str(val)

        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_obj)


def setup_structured_logging(log_dir: str = "data/logs", max_bytes: int = 10 * 1024 * 1024, backup_count: int = 5):
    """Configure rotating JSON log file handler for WIPIT."""
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    log_file = os.path.join(log_dir, "wipit.log")

    handler = RotatingFileHandler(
        log_file,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8"
    )
    handler.setFormatter(JsonLogFormatter())
    handler.setLevel(logging.INFO)

    root_logger = logging.getLogger("wipit")
    root_logger.setLevel(logging.INFO)

    # Avoid duplicate handlers on hot reloads
    if not any(isinstance(h, RotatingFileHandler) for h in root_logger.handlers):
        root_logger.addHandler(handler)
