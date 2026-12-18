import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib  # type: ignore

from pydantic import BaseModel, Field


class GeneralSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8765
    database_path: str = "./data/wipit.db"
    # A server database (PostgreSQL, e.g. Supabase). Comes from the DATABASE_URL environment variable, never from
    # wipit.toml, because it carries a password. When unset, WIPIT uses the SQLite file at `database_path`.
    database_url: Optional[str] = None
    # "local" (the default, laptop install) or "production" (hosted). Set with WIPIT_ENV.
    env: str = "local"


class OllamaSettings(BaseModel):
    # False on a cloud-only server (DEFAULT_AI_PROVIDER set): no local model is contacted, auto-started or reported.
    enabled: bool = True
    base_url: str = "http://localhost:11434"
    chat_model: str = "phi4-mini:latest"
    embed_model: str = "bge-m3:latest"
    # Seconds with NO output from the model before giving up. Output is streamed, so a slow model that is still
    # writing never trips this; only a stalled or overloaded one does.
    request_timeout_seconds: float = 120.0
    # Hard ceiling for one call, however steadily it streams. Stops a runaway generation from tying up the laptop.
    max_total_seconds: float = 900.0
    # Context window handed to Ollama. Ollama's own default is small and silently drops the start of long prompts.
    # Bigger costs RAM (about 0.13 MB per token for a 4B model), so keep it as small as the batches allow.
    num_ctx: int = 4096
    # How long the chat model stays in RAM after a call. Long enough to span one document's batches, short enough
    # to hand the memory back afterwards.
    keep_alive: str = "5m"
    # CPU threads for generation. None lets Ollama decide; on hybrid Intel CPUs a lower number can be faster.
    num_thread: Optional[int] = None
    # Refuse to load a model that cannot fit in free RAM (plus this headroom, in GB) instead of freezing the machine.
    # The task then falls back to the rule-based reader. Set to 0 to turn the check off.
    min_free_ram_gb: float = 0.6


class ReconciliationSettings(BaseModel):
    auto_transition_threshold: float = 0.85
    review_flag_threshold: float = 0.60
    top_k_candidates: int = 3
    author_affinity_boost: float = 0.10


class GitObserverSettings(BaseModel):
    mode: str = "hook"  # "hook" | "poll" | "watch"
    poll_interval_seconds: int = 30


class SanitizerSettings(BaseModel):
    max_diff_tokens: int = 4000
    redact_secrets: bool = True
    ignored_extensions: List[str] = Field(
        default_factory=lambda: [
            ".lock", ".min.js", ".min.css", ".map", ".wasm",
            ".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg",
            ".woff", ".woff2", ".ttf", ".eot", ".pdf"
        ]
    )
    ignored_filenames: List[str] = Field(
        default_factory=lambda: [
            "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
            "poetry.lock", "cargo.lock", "composer.lock", "gemfile.lock"
        ]
    )
    ignored_paths: List[str] = Field(
        default_factory=lambda: [
            "node_modules/", "dist/", "build/", ".next/",
            "__pycache__/", ".venv/", "vendor/", ".git/"
        ]
    )


class SecuritySettings(BaseModel):
    allowed_origins: List[str] = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:8765",
            "http://127.0.0.1:8765",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )
    # A regex for extra allowed origins, e.g. r"https://([a-z0-9-]+\.)?wipit\.dev" for preview subdomains.
    allowed_origin_regex: Optional[str] = None
    # Host names the server answers to, on top of localhost / 127.0.0.1 / the bind host (DNS rebinding guard).
    # A hosted backend must list its public name here, e.g. "api.wipit.dev".
    allowed_hosts: List[str] = Field(default_factory=list)
    token_path: str = "./data/.wipit_token"


class AIProviderSettings(BaseModel):
    """
    One model provider (improve02 §4.2). `type`:
      - "ollama": local, uses [ollama] settings unless overridden here
      - "openai_compatible": any OpenAI-compatible chat endpoint (e.g. xAI Grok, Google Gemini)
    API keys are NEVER configured here: only the *name* of the environment variable / secrets entry.
    """
    type: str = "ollama"
    base_url: Optional[str] = None
    model: Optional[str] = None
    # Tried in order when `model` is overloaded (HTTP 5xx) or times out. Same provider, same key.
    fallback_models: List[str] = Field(default_factory=list)
    embed_model: Optional[str] = None
    api_key_env: Optional[str] = None
    rpm_limit: Optional[int] = None      # requests per minute (free tiers)
    rpd_limit: Optional[int] = None      # requests per day
    context_tokens: int = 8000
    timeout_seconds: float = 120.0
    json_mode: bool = True


# Which providers each AI task may use, in order of preference (first available wins).
# Cloud providers are additionally gated by per-project consent.
DEFAULT_AI_ROUTING: Dict[str, List[str]] = {
    "doc_classify": ["local"],
    "req_extract": ["local"],
    "decompose": ["local"],
    "commit_intent": ["local"],
    "commit_judge": ["local"],
    "summarize": ["local"],
    "embeddings": ["local"],
}

# Task -> which consent flag must be granted before a non-local provider may be used.
AI_TASK_CONSENT: Dict[str, str] = {
    "doc_classify": "cloud_documents_allowed",
    "req_extract": "cloud_documents_allowed",
    "decompose": "cloud_documents_allowed",
    "summarize": "cloud_documents_allowed",
    "plan_understand": "cloud_documents_allowed",
    "plan_features": "cloud_documents_allowed",
    "plan_tasks": "cloud_documents_allowed",
    "commit_intent": "cloud_commits_allowed",
    "commit_judge": "cloud_commits_allowed",
    "embeddings": "never",  # embeddings stay local (vectors must stay comparable over time)
}


class AISettings(BaseModel):
    providers: Dict[str, AIProviderSettings] = Field(default_factory=dict)
    routing: Dict[str, List[str]] = Field(default_factory=dict)
    secrets_path: str = "./data/secrets.toml"

    # The provider a cloud-only server uses for every task (DEFAULT_AI_PROVIDER). None on a laptop install.
    default_provider: Optional[str] = None

    def provider_map(self, ollama: "OllamaSettings") -> Dict[str, AIProviderSettings]:
        merged = dict(self.providers)
        if not ollama.enabled:
            merged.pop("local", None)
            return merged
        local = merged.get("local") or AIProviderSettings(type="ollama")
        local.base_url = local.base_url or ollama.base_url
        local.model = local.model or ollama.chat_model
        local.embed_model = local.embed_model or ollama.embed_model
        local.timeout_seconds = ollama.request_timeout_seconds
        merged["local"] = local
        return merged

    def route(self, task: str) -> List[str]:
        return list(self.routing.get(task) or DEFAULT_AI_ROUTING.get(task) or ["local"])


class Settings(BaseModel):
    general: GeneralSettings = Field(default_factory=GeneralSettings)
    ollama: OllamaSettings = Field(default_factory=OllamaSettings)
    reconciliation: ReconciliationSettings = Field(default_factory=ReconciliationSettings)
    git_observer: GitObserverSettings = Field(default_factory=GitObserverSettings)
    sanitizer: SanitizerSettings = Field(default_factory=SanitizerSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
    ai: AISettings = Field(default_factory=AISettings)


def find_config_path() -> Optional[Path]:
    """Find wipit.toml by searching env var, current directory, and parent directories."""
    env_path = os.environ.get("WIPIT_CONFIG")
    if env_path and Path(env_path).is_file():
        return Path(env_path)

    # Search current and parent directories
    current = Path.cwd().resolve()
    for parent in [current] + list(current.parents):
        candidate = parent / "wipit.toml"
        if candidate.is_file():
            return candidate

    return None


def normalize_database_url(url: Optional[str]) -> Optional[str]:
    """Turn a provider's connection string into one SQLAlchemy accepts.

    Supabase, Render and Heroku hand out `postgres://...`, which SQLAlchemy 2 rejects; plain `postgresql://` would
    pick whatever driver happens to be installed. Both become `postgresql+psycopg2://`.
    """
    if not url or not url.strip():
        return None
    url = url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+psycopg2://" + url[len("postgres://"):]
    elif url.startswith("postgresql://"):
        url = "postgresql+psycopg2://" + url[len("postgresql://"):]
    return url


def _split_env_list(value: Optional[str]) -> List[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


# Built in for the hosted deployment (WIPIT_ENV=production): the marketing site, the web app, any *.wipit.dev
# preview, and the API's own public name.
PRODUCTION_ORIGINS = ["https://wipit.dev", "https://app.wipit.dev"]
PRODUCTION_ORIGIN_REGEX = r"https://([a-z0-9-]+\.)*wipit\.dev"
PRODUCTION_HOSTS = ["api.wipit.dev"]


# Every task that calls a model. A cloud-only server routes all of them to its one provider.
GENERATION_TASKS = [
    "doc_classify", "req_extract", "decompose", "summarize",
    "plan_understand", "plan_features", "plan_tasks",
    "commit_intent", "commit_judge",
]

# Google's OpenAI-compatible endpoint, and the hosted default models (override with GEMINI_MODEL).
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
# Flash-lite first: it answers in about 1.5 s, where the larger flash models timed out (40 s+) in testing.
GEMINI_DEFAULT_MODEL = "gemini-3.5-flash-lite"
GEMINI_DEFAULT_FALLBACKS = ["gemini-3.1-flash-lite"]


def _apply_cloud_ai(settings: Settings, provider: str) -> None:
    """Cloud-only AI (DEFAULT_AI_PROVIDER): route every task to `provider`, and switch the local model off.

    The provider comes from wipit.toml when it is defined there; otherwise "gemini" is built from the environment
    (GEMINI_API_KEY, optional GEMINI_MODEL / GEMINI_FALLBACK_MODELS), so a server needs no wipit.toml.
    Per-project cloud consent still exists, but defaults to ON here (see `cloud_ai_on_by_default`); a project can
    still switch it off in its settings.
    """
    ai = settings.ai
    if provider == "gemini":
        cfg = ai.providers.get("gemini") or AIProviderSettings(
            type="openai_compatible",
            base_url=GEMINI_BASE_URL,
            model=GEMINI_DEFAULT_MODEL,
            fallback_models=list(GEMINI_DEFAULT_FALLBACKS),
            json_mode=False,  # prompts demand JSON; WIPIT validates and repairs once
            rpm_limit=10,
            rpd_limit=250,
            context_tokens=200000,
            timeout_seconds=90.0,
        )
        if os.environ.get("GEMINI_MODEL", "").strip():
            cfg.model = os.environ["GEMINI_MODEL"].strip()
        fallbacks = _split_env_list(os.environ.get("GEMINI_FALLBACK_MODELS"))
        if fallbacks:
            cfg.fallback_models = fallbacks
        # WIPIT's own request budget for the whole server (every user shares it). Match it to the Gemini plan:
        # past it, AI work falls back to rules until the next minute/day. 0 = no WIPIT-side limit (Gemini's own
        # 429s are still respected).
        for env_name, attr in (("GEMINI_RPM_LIMIT", "rpm_limit"), ("GEMINI_RPD_LIMIT", "rpd_limit")):
            raw = os.environ.get(env_name, "").strip()
            if raw:
                try:
                    setattr(cfg, attr, max(0, int(raw)) or None)
                except ValueError:
                    raise ValueError(f"{env_name} must be a whole number, got {raw!r}")
        # GEMINI_API_KEY is the hosted name; WIPIT_GEMINI_API_KEY is what laptop installs already use.
        if os.environ.get("GEMINI_API_KEY", "").strip() or not cfg.api_key_env:
            cfg.api_key_env = "GEMINI_API_KEY"
        ai.providers["gemini"] = cfg
    elif provider not in ai.providers:
        raise ValueError(f"DEFAULT_AI_PROVIDER={provider!r} is not defined in wipit.toml [ai.providers]")

    ai.default_provider = provider
    for task in GENERATION_TASKS:
        ai.routing[task] = [provider]
    ai.routing["embeddings"] = []  # embeddings are local-only by design; with no local model there are none
    if os.environ.get("WIPIT_LOCAL_AI", "").strip().lower() not in ("1", "on", "true", "yes"):
        settings.ollama.enabled = False


def cloud_ai_on_by_default(settings: Optional[Settings] = None) -> bool:
    """Whether a project that never chose gets cloud AI for documents and commits.

    On a cloud-only server (DEFAULT_AI_PROVIDER) there is no local model to fall back to, so cloud AI is the only
    AI and is on unless the project turns it off. A laptop install keeps it opt-in.
    """
    settings = settings or get_settings()
    return bool(settings.ai.default_provider)


def apply_env_overrides(settings: Settings) -> Settings:
    """Deployment settings that come from the environment (Render, Docker) rather than wipit.toml.

    - DATABASE_URL: PostgreSQL connection string (secret; never logged).
    - WIPIT_ENV: "production" on a hosted server.
    - WIPIT_ALLOWED_ORIGINS: comma-separated origins, added to the configured ones.
    - WIPIT_ALLOWED_ORIGIN_REGEX: one regex for extra origins.
    - WIPIT_ALLOWED_HOSTS: comma-separated public host names of this backend.
    """
    db_url = normalize_database_url(os.environ.get("DATABASE_URL"))
    if db_url:
        settings.general.database_url = db_url
    env = os.environ.get("WIPIT_ENV")
    if env:
        settings.general.env = env.strip().lower()
    production = settings.general.env == "production"
    if production and not settings.security.allowed_origin_regex:
        settings.security.allowed_origin_regex = PRODUCTION_ORIGIN_REGEX
    extra_origins = (PRODUCTION_ORIGINS if production else []) + [
        o.rstrip("/") for o in _split_env_list(os.environ.get("WIPIT_ALLOWED_ORIGINS"))
    ]
    for origin in extra_origins:
        if origin not in settings.security.allowed_origins:
            settings.security.allowed_origins.append(origin)
    default_ai = os.environ.get("DEFAULT_AI_PROVIDER", "").strip().lower()
    if default_ai:
        _apply_cloud_ai(settings, default_ai)
    regex = os.environ.get("WIPIT_ALLOWED_ORIGIN_REGEX")
    if regex and regex.strip():
        settings.security.allowed_origin_regex = regex.strip()
    for host in (PRODUCTION_HOSTS if production else []) + _split_env_list(os.environ.get("WIPIT_ALLOWED_HOSTS")):
        host = host.lower()
        if host not in settings.security.allowed_hosts:
            settings.security.allowed_hosts.append(host)
    # A hosted server has no post-commit hook pointing at it (that hook posts to a laptop's localhost), so new
    # commits are found by fetching each connected repository on a timer.
    if is_hosted(settings):
        settings.git_observer.mode = "poll"
    mode = os.environ.get("WIPIT_GIT_OBSERVER_MODE", "").strip().lower()
    if mode:
        settings.git_observer.mode = mode
    interval = os.environ.get("WIPIT_GIT_POLL_SECONDS", "").strip()
    if interval:
        settings.git_observer.poll_interval_seconds = max(15, int(interval))
    elif is_hosted(settings):
        settings.git_observer.poll_interval_seconds = 120
    return settings


def is_hosted(settings: Optional["Settings"] = None) -> bool:
    """A shared server on the internet (WIPIT_ENV=production) rather than someone's own laptop.

    Hosted servers never touch their own filesystem on a user's behalf: no local folders, no folder browsing, no
    `git init`. Repositories are connected by URL and cloned into the server's working directory.
    """
    if os.environ.get("WIPIT_HOSTED", "").strip().lower() in ("1", "true", "yes", "on"):
        return True
    settings = settings or get_settings()
    return settings.general.env == "production"


@lru_cache()
def get_settings(config_path: Optional[str] = None) -> Settings:
    """Load settings from wipit.toml if found (otherwise defaults), then apply environment overrides."""
    target_path = Path(config_path) if config_path else find_config_path()

    if target_path and target_path.is_file():
        with open(target_path, "rb") as f:
            data = tomllib.load(f)
            return apply_env_overrides(Settings(**data))

    return apply_env_overrides(Settings())
