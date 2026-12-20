import json
import logging
from typing import Optional, Dict, Any
from sqlalchemy.orm import Session
from app.config import cloud_ai_on_by_default, get_settings
from app.models import Project
from app.schemas.settings import (
    ProjectSettings, 
    EffectiveSettings, 
    AUTOMATION_PRESETS
)

logger = logging.getLogger("wipit.settings_resolver")


class ProjectSettingsResolver:
    """Resolves hierarchical settings: Global wipit.toml < Automation Preset < Project Explicit Overrides."""

    @classmethod
    def resolve_effective_settings(cls, project: Optional[Project] = None) -> EffectiveSettings:
        return cls.resolve(project)

    @staticmethod
    def resolve(project: Optional[Project] = None) -> EffectiveSettings:
        global_cfg = get_settings()
        recon_cfg = global_cfg.reconciliation

        # 1. Start with Global defaults from wipit.toml
        resolved_values: Dict[str, Any] = {
            "automation_preset": "BALANCED",
            "auto_transition_enabled": True,
            "auto_transition_threshold": getattr(recon_cfg, "auto_transition_threshold", 0.85),
            "review_flag_threshold": getattr(recon_cfg, "review_flag_threshold", 0.60),
            "author_affinity_boost": getattr(recon_cfg, "author_affinity_boost", 0.10),
            "top_k_candidates": getattr(recon_cfg, "top_k_candidates", 3),
            "review_owner_user_id": None,
            "tracked_branches": [],
            "archetype": "CUSTOM",
            # Repos used without a project keep the previous behaviour level (auto In Review only);
            # every project without an explicit level is SHADOW (improve02 §4.3).
            "trust_level": "ASSISTED",
            # Opt-in on a laptop; on by default on a cloud-only server (app.config.cloud_ai_on_by_default).
            "cloud_documents_allowed": cloud_ai_on_by_default(global_cfg),
            "cloud_commits_allowed": cloud_ai_on_by_default(global_cfg),
        }
        sources: Dict[str, str] = {k: "GLOBAL" for k in resolved_values}

        if not project:
            return EffectiveSettings(**resolved_values, sources=sources)

        resolved_values["trust_level"] = "SHADOW"
        sources["trust_level"] = "GLOBAL"

        # Base archetype from project entity
        if project.archetype:
            resolved_values["archetype"] = project.archetype
            sources["archetype"] = "PROJECT_OVERRIDE"

        # 2. Parse Project.settings_json
        parsed_settings = {}
        if project.settings_json:
            try:
                raw = json.loads(project.settings_json)
                if isinstance(raw, dict):
                    parsed_settings = ProjectSettings(**raw).model_dump(exclude_unset=True)
            except Exception as e:
                logger.warning(f"Could not parse settings_json for project {project.id}: {e}")

        # 3. Apply Automation Preset defaults ONLY if the project explicitly chose a preset.
        #    Without an explicit preset, wipit.toml values stay in effect (global < preset < override).
        preset_name = (parsed_settings.get("automation_preset") or "").upper()
        if preset_name in AUTOMATION_PRESETS:
            resolved_values["automation_preset"] = preset_name
            sources["automation_preset"] = "PROJECT_OVERRIDE"

            preset_defs = AUTOMATION_PRESETS[preset_name]
            for key, val in preset_defs.items():
                resolved_values[key] = val
                sources[key] = "PRESET"

        # 4. Apply explicit project overrides
        for key, val in parsed_settings.items():
            if key == "automation_preset":
                continue
            if val is not None:
                resolved_values[key] = val
                sources[key] = "PROJECT_OVERRIDE"

        return EffectiveSettings(**resolved_values, sources=sources)

    @classmethod
    def resolve_by_id(cls, db: Session, project_id: Optional[str]) -> EffectiveSettings:
        if not project_id:
            return cls.resolve(None)
        project = db.query(Project).filter(Project.id == project_id).first()
        return cls.resolve(project)

    @classmethod
    def suggest_calibration(cls, db: Session, project: Project):
        from app.models import Reconciliation, Task
        from app.schemas.settings import CalibrationSuggestion

        effective = cls.resolve(project)
        
        # Get last 50 reviewed reconciliations for this project
        reviews = (
            db.query(Reconciliation)
            .join(Task, Task.id == Reconciliation.task_id)
            .filter(Task.project_id == project.id, Reconciliation.is_approved.isnot(None))
            .order_by(Reconciliation.reviewed_at.desc())
            .limit(50)
            .all()
        )

        total_reviews = len(reviews)
        approved = sum(1 for r in reviews if r.is_approved is True)
        rejected = sum(1 for r in reviews if r.is_approved is False)
        rate = round(approved / total_reviews, 3) if total_reviews > 0 else 0.0

        # High confidence subset (score >= 0.80)
        high_conf = [r for r in reviews if (r.confidence_score or 0.0) >= 0.80]
        high_conf_approved = sum(1 for r in high_conf if r.is_approved is True)
        high_conf_rate = (high_conf_approved / len(high_conf)) if high_conf else 0.0

        has_suggestion = False
        suggested_auto = None
        suggested_review = None
        reason = f"Current review approval rate is {rate * 100:.1f}% across {total_reviews} reviewed transitions."

        if total_reviews >= 5 and len(high_conf) >= 3 and high_conf_rate >= 0.90:
            if effective.auto_transition_threshold > 0.80:
                has_suggestion = True
                suggested_auto = 0.80
                reason = (
                    f"Last {total_reviews} reviews: {high_conf_rate * 100:.0f}% of items with confidence >= 0.80 were approved. "
                    f"Suggest lowering auto-transition threshold from {effective.auto_transition_threshold} to 0.80 to reduce manual review friction."
                )
        elif total_reviews >= 5 and rate < 0.50:
            if effective.auto_transition_threshold < 0.92:
                has_suggestion = True
                suggested_auto = min(0.95, round(effective.auto_transition_threshold + 0.05, 2))
                reason = (
                    f"High rejection rate ({rejected}/{total_reviews} rejected). "
                    f"Suggest raising auto-transition threshold to {suggested_auto} for safer oversight."
                )

        return CalibrationSuggestion(
            project_id=project.id,
            total_reviews=total_reviews,
            approved_count=approved,
            rejected_count=rejected,
            approval_rate=rate,
            current_auto_threshold=effective.auto_transition_threshold,
            current_review_threshold=effective.review_flag_threshold,
            suggested_auto_threshold=suggested_auto,
            suggested_review_threshold=suggested_review,
            has_suggestion=has_suggestion,
            recommendation_reason=reason
        )

