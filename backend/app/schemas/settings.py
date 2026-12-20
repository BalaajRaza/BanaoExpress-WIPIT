from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field, ConfigDict

AUTOMATION_PRESETS: Dict[str, Dict[str, Any]] = {
    "MANUAL": {
        "auto_transition_enabled": False,
        "auto_transition_threshold": 1.0,
        "review_flag_threshold": 0.60,
        "author_affinity_boost": 0.10,
    },
    "CONSERVATIVE": {
        "auto_transition_enabled": True,
        "auto_transition_threshold": 0.92,
        "review_flag_threshold": 0.65,
        "author_affinity_boost": 0.05,
    },
    "BALANCED": {
        "auto_transition_enabled": True,
        "auto_transition_threshold": 0.85,
        "review_flag_threshold": 0.60,
        "author_affinity_boost": 0.10,
    },
    "AUTONOMOUS": {
        "auto_transition_enabled": True,
        "auto_transition_threshold": 0.78,
        "review_flag_threshold": 0.55,
        "author_affinity_boost": 0.15,
    },
}


class ProjectSettings(BaseModel):
    """Explicit project settings stored in Project.settings_json."""
    automation_preset: Optional[str] = Field("BALANCED", description="MANUAL | CONSERVATIVE | BALANCED | AUTONOMOUS")
    auto_transition_enabled: Optional[bool] = Field(None, description="Global switch for autonomous status changes")
    auto_transition_threshold: Optional[float] = Field(None, ge=0.0, le=1.0)
    review_flag_threshold: Optional[float] = Field(None, ge=0.0, le=1.0)
    author_affinity_boost: Optional[float] = Field(None, ge=0.0, le=0.5)
    top_k_candidates: Optional[int] = Field(None, ge=1, le=10)
    review_owner_user_id: Optional[str] = None
    tracked_branches: Optional[List[str]] = Field(default_factory=list)
    archetype: Optional[str] = "CUSTOM"
    # improve02 §4.3: how much WIPIT may do without the PM. New projects: SHADOW.
    trust_level: Optional[str] = Field(None, pattern="^(SHADOW|ASSISTED|AUTONOMOUS)$")
    # improve02 §4.2.5: explicit per-project consent before any content leaves the machine.
    cloud_documents_allowed: Optional[bool] = None
    cloud_commits_allowed: Optional[bool] = None

    model_config = ConfigDict(extra="ignore")


class SettingFieldMetadata(BaseModel):
    value: Any
    source: Literal["GLOBAL", "PRESET", "PROJECT_OVERRIDE"]


class EffectiveSettings(BaseModel):
    """Computed runtime settings resulting from Global -> Preset -> Project resolution."""
    automation_preset: str = "BALANCED"
    auto_transition_enabled: bool = True
    auto_transition_threshold: float = 0.85
    review_flag_threshold: float = 0.60
    author_affinity_boost: float = 0.10
    top_k_candidates: int = 3
    review_owner_user_id: Optional[str] = None
    tracked_branches: List[str] = []
    archetype: str = "CUSTOM"
    trust_level: str = "SHADOW"
    cloud_documents_allowed: bool = False
    cloud_commits_allowed: bool = False

    sources: Dict[str, str] = Field(default_factory=dict)


class CalibrationSuggestion(BaseModel):
    project_id: str
    total_reviews: int
    approved_count: int
    rejected_count: int
    approval_rate: float
    current_auto_threshold: float
    current_review_threshold: float
    suggested_auto_threshold: Optional[float] = None
    suggested_review_threshold: Optional[float] = None
    has_suggestion: bool
    recommendation_reason: str



TRUST_LEVELS = ("SHADOW", "ASSISTED", "AUTONOMOUS")
