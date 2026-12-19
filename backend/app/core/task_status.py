"""
The board's three columns, the one status list for tasks.

  TO_DO      nothing has landed for the task yet
  IN_REVIEW  code has landed for it (part of the work, or all of it on a side branch): a person checks it
  DONE       every acceptance criterion has evidence on the tracked branch, or a person marked it done

Earlier versions also had BACKLOG and IN_PROGRESS. Stored rows were converted by migration 0017; anything that
still sends the old names (older clients, the CLI, an AI answer) is read through `normalize`.
"""
from typing import Optional

TO_DO = "TO_DO"
IN_REVIEW = "IN_REVIEW"
DONE = "DONE"
STATUSES = (TO_DO, IN_REVIEW, DONE)
OPEN_STATUSES = (TO_DO, IN_REVIEW)
STATUS_PATTERN = "^(TO_DO|IN_REVIEW|DONE)$"

LEGACY = {"BACKLOG": TO_DO, "IN_PROGRESS": IN_REVIEW}


def normalize(status: Optional[str]) -> Optional[str]:
    """Old or loosely written names to one of STATUSES. Other values (NO_CHANGE, None) pass through."""
    if status is None:
        return None
    s = str(status).strip().upper().replace(" ", "_").replace("-", "_")
    if s == "TODO":
        s = TO_DO
    return LEGACY.get(s, s)
