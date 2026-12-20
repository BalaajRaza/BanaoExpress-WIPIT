"""
Calibration (improve02 §8.4) and trust-level proposals (§4.3).

A COMMIT_MATCH decision counts as:
  agreed    - ACCEPTED or EDITED by the PM, or auto-APPLIED and not undone for 7 days
  disagreed - REJECTED or UNDONE
  pending   - anything else (not counted)
Agreement per score bucket is only presented as calibrated with n >= 20.
"""
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from app.models import AIDecision, Project
from app.services.decision_service import decision_service, signal

BUCKETS = [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.0001)]
MIN_SAMPLE = 20
LEVELS = ["SHADOW", "ASSISTED", "AUTONOMOUS"]
UP_MIN_DECISIONS, UP_MIN_AGREEMENT, UP_WINDOW_DAYS = 30, 0.90, 30
DOWN_WINDOW, DOWN_MAX_UNDO_RATE = 20, 0.15


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def outcome(d: AIDecision, now: Optional[datetime] = None) -> Optional[bool]:
    now = now or datetime.now(timezone.utc)
    if d.status in ("ACCEPTED", "EDITED"):
        return True
    if d.status in ("REJECTED", "UNDONE"):
        return False
    if d.status == "APPLIED" and _aware(d.created_at) and now - _aware(d.created_at) >= timedelta(days=7):
        return True
    return None


def _label(lo: float, hi: float) -> str:
    return f"{lo:.1f}–{min(hi, 1.0):.1f}"


def _commit_decisions(db: Session, project_id: str, since: Optional[datetime] = None) -> List[AIDecision]:
    q = db.query(AIDecision).filter(AIDecision.project_id == project_id, AIDecision.kind == "COMMIT_MATCH",
                                    AIDecision.confidence.isnot(None))
    if since is not None:
        q = q.filter(AIDecision.created_at >= since.replace(tzinfo=None))
    return q.all()


def buckets(db: Session, project_id: str) -> List[Dict[str, Any]]:
    now = datetime.now(timezone.utc)
    rows = [(d.confidence, outcome(d, now)) for d in _commit_decisions(db, project_id)]
    out = []
    for lo, hi in BUCKETS:
        resolved = [o for c, o in rows if lo <= c < hi and o is not None]
        agreed = sum(1 for o in resolved if o)
        out.append({
            "bucket": _label(lo, hi), "lo": lo, "hi": min(hi, 1.0), "resolved": len(resolved), "agreed": agreed,
            "agreement_rate": round(agreed / len(resolved), 4) if resolved else None,
            "calibrated": len(resolved) >= MIN_SAMPLE,
        })
    return out


def for_score(db: Session, project_id: Optional[str], score: Optional[float]) -> Optional[Dict[str, Any]]:
    """Calibration snapshot stored on a new decision (UI shows the rate only when sample_size >= 20)."""
    if not project_id or score is None:
        return None
    for b in buckets(db, project_id):
        if b["lo"] <= score < b["hi"] + (0.0001 if b["hi"] >= 1.0 else 0):
            return {"bucket": b["bucket"], "agreement_rate": b["agreement_rate"], "sample_size": b["resolved"]}
    return {"bucket": None, "agreement_rate": None, "sample_size": 0}


def evaluate_trust(db: Session, project: Project) -> Dict[str, Any]:
    """Return {'level', 'suggestion': 'UP'|'DOWN'|None, 'evidence': {...}} using the §4.3 rules."""
    from app.services.settings_resolver import ProjectSettingsResolver
    eff = ProjectSettingsResolver.resolve(project)
    level = eff.trust_level if eff.trust_level in LEVELS else "SHADOW"
    now = datetime.now(timezone.utc)

    recent = _commit_decisions(db, project.id, since=now - timedelta(days=UP_WINDOW_DAYS))
    resolved = [(d, outcome(d, now)) for d in recent]
    resolved = [(d, o) for d, o in resolved if o is not None]
    above = [o for d, o in resolved if d.confidence >= eff.auto_transition_threshold]
    agreement_above = sum(1 for o in above if o) / len(above) if above else None

    auto = (db.query(AIDecision).filter(AIDecision.project_id == project.id, AIDecision.kind == "COMMIT_MATCH",
                                        AIDecision.status.in_(["APPLIED", "UNDONE"]))
            .order_by(AIDecision.created_at.desc()).limit(DOWN_WINDOW).all())
    auto_applied = [d for d in auto if (d.output or {}).get("action") == "AUTO_APPLY"]
    undo_rate = (sum(1 for d in auto_applied if d.status == "UNDONE") / len(auto_applied)) if auto_applied else None

    evidence = {
        "resolved_last_30_days": len(resolved), "above_auto_threshold": len(above),
        "agreement_above_threshold": None if agreement_above is None else round(agreement_above, 4),
        "auto_applied_recent": len(auto_applied), "undo_rate": None if undo_rate is None else round(undo_rate, 4),
        "auto_threshold": eff.auto_transition_threshold,
    }
    suggestion = None
    if (level != LEVELS[-1] and len(resolved) >= UP_MIN_DECISIONS and agreement_above is not None
            and agreement_above >= UP_MIN_AGREEMENT):
        suggestion = "UP"
    elif level != LEVELS[0] and len(auto_applied) >= 5 and undo_rate is not None and undo_rate > DOWN_MAX_UNDO_RATE:
        suggestion = "DOWN"
    return {"level": level, "suggestion": suggestion, "evidence": evidence}


def refresh_trust_proposal(db: Session, project: Project) -> Optional[AIDecision]:
    """Create a TRUST_PROPOSAL decision when the rules say so and none is pending (never changes the level itself)."""
    pending = db.query(AIDecision).filter(AIDecision.project_id == project.id, AIDecision.kind == "TRUST_PROPOSAL",
                                          AIDecision.status == "PROPOSED").first()
    result = evaluate_trust(db, project)
    if pending or not result["suggestion"]:
        return pending
    level, ev = result["level"], result["evidence"]
    target = LEVELS[LEVELS.index(level) + (1 if result["suggestion"] == "UP" else -1)]
    if result["suggestion"] == "UP":
        summary = (f"Move up to {target.title()}: you agreed with {ev['agreement_above_threshold']:.0%} of "
                   f"{ev['above_auto_threshold']} confident suggestions in the last 30 days")
        signals = [signal("agreement_above_threshold", ev["agreement_above_threshold"], None,
                          f"Agreement on suggestions scoring ≥ {ev['auto_threshold']:.2f} (needs ≥ 90%)"),
                   signal("resolved_decisions", min(1.0, ev["resolved_last_30_days"] / UP_MIN_DECISIONS), None,
                          f"{ev['resolved_last_30_days']} decisions resolved in 30 days (needs ≥ {UP_MIN_DECISIONS})",
                          display=str(ev["resolved_last_30_days"]))]
    else:
        summary = (f"Step down to {target.title()}: {ev['undo_rate']:.0%} of the last {ev['auto_applied_recent']} "
                   "automatic changes were undone")
        signals = [signal("undo_rate", ev["undo_rate"], None, "Share of recent automatic changes you undid (limit 15%)")]
    decision = decision_service.create(
        db, kind="TRUST_PROPOSAL", project_id=project.id, subject_type="PROJECT", subject_id=project.id,
        signals=signals, inputs=ev, output={"from": level, "to": target, "direction": result["suggestion"], "summary": summary},
        engine="DETERMINISTIC", status="PROPOSED",
    )
    db.commit()
    return decision


def apply_trust_proposal(db: Session, decision: AIDecision) -> None:
    project = db.query(Project).filter(Project.id == decision.project_id).first()
    if not project:
        raise LookupError("Project not found")
    settings = json.loads(project.settings_json or "{}")
    settings["trust_level"] = decision.output.get("to")
    project.settings_json = json.dumps(settings)
