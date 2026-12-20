"""Hosted-deployment settings: DATABASE_URL, production origins and hosts (Render + Supabase)."""
import pytest

from app import config
from app.config import Settings, apply_env_overrides, normalize_database_url
from app.core import security


@pytest.fixture
def clean_env(monkeypatch):
    for name in ("DATABASE_URL", "WIPIT_ENV", "WIPIT_ALLOWED_ORIGINS", "WIPIT_ALLOWED_ORIGIN_REGEX", "WIPIT_ALLOWED_HOSTS"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.mark.parametrize(
    "raw, expected",
    [
        (None, None),
        ("   ", None),
        ("postgres://u:p@db.example:5432/postgres", "postgresql+psycopg2://u:p@db.example:5432/postgres"),
        ("postgresql://u:p%40x@h:6543/postgres", "postgresql+psycopg2://u:p%40x@h:6543/postgres"),
        ("postgresql+psycopg2://u:p@h/db", "postgresql+psycopg2://u:p@h/db"),
        ("sqlite:///tmp/x.db", "sqlite:///tmp/x.db"),
    ],
)
def test_normalize_database_url(raw, expected):
    assert normalize_database_url(raw) == expected


def test_local_defaults_unchanged_without_env(clean_env):
    s = apply_env_overrides(Settings())
    assert s.general.database_url is None
    assert s.general.env == "local"
    assert "https://app.wipit.dev" not in s.security.allowed_origins
    assert s.security.allowed_hosts == []
    assert s.security.allowed_origin_regex is None


def test_production_env_adds_wipit_origins_and_api_host(clean_env):
    clean_env.setenv("WIPIT_ENV", "production")
    clean_env.setenv("DATABASE_URL", "postgres://u:p@h:5432/postgres")
    s = apply_env_overrides(Settings())
    assert s.general.database_url.startswith("postgresql+psycopg2://")
    assert {"https://wipit.dev", "https://app.wipit.dev", "http://localhost:3000"} <= set(s.security.allowed_origins)
    assert "api.wipit.dev" in s.security.allowed_hosts
    assert s.security.allowed_origin_regex


def test_extra_origins_and_hosts_from_env(clean_env):
    clean_env.setenv("WIPIT_ALLOWED_ORIGINS", "https://staging.example.com/, https://b.example.com")
    clean_env.setenv("WIPIT_ALLOWED_HOSTS", "wipit-api.onrender.com")
    s = apply_env_overrides(Settings())
    assert "https://staging.example.com" in s.security.allowed_origins
    assert "https://b.example.com" in s.security.allowed_origins
    assert s.security.allowed_hosts == ["wipit-api.onrender.com"]


def test_production_host_and_origin_checks(clean_env):
    clean_env.setenv("WIPIT_ENV", "production")
    s = apply_env_overrides(Settings())
    clean_env.setattr(security, "get_settings", lambda: s)

    # Without api.wipit.dev here, the DNS-rebinding guard answered every hosted request with 403.
    assert security.is_host_allowed("api.wipit.dev") is True
    assert security.is_host_allowed("localhost:8765") is True
    assert security.is_host_allowed("attacker.com") is False

    assert security.is_origin_allowed("https://app.wipit.dev") is True
    assert security.is_origin_allowed("https://preview-12.wipit.dev") is True
    assert security.is_origin_allowed("https://wipit.dev.attacker.com") is False
    assert security.is_origin_allowed("https://evilwipit.dev") is False
    assert security.is_origin_allowed("http://app.wipit.dev") is False


def test_production_constants_match_the_domain_plan():
    assert config.PRODUCTION_ORIGINS == ["https://wipit.dev", "https://app.wipit.dev"]
    assert config.PRODUCTION_HOSTS == ["api.wipit.dev"]


# ---------------------------------------------------------------- cloud-only AI (DEFAULT_AI_PROVIDER)

@pytest.fixture
def cloud_env(clean_env):
    for name in ("DEFAULT_AI_PROVIDER", "GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_FALLBACK_MODELS", "WIPIT_LOCAL_AI",
                 "GEMINI_RPM_LIMIT", "GEMINI_RPD_LIMIT"):
        clean_env.delenv(name, raising=False)
    return clean_env


def test_no_default_provider_keeps_local_ollama(cloud_env):
    s = apply_env_overrides(Settings())
    assert s.ai.default_provider is None
    assert s.ollama.enabled is True
    assert "local" in s.ai.provider_map(s.ollama)


def test_gemini_cloud_only_without_wipit_toml(cloud_env):
    cloud_env.setenv("DEFAULT_AI_PROVIDER", "gemini")
    cloud_env.setenv("GEMINI_API_KEY", "test-key-not-real")
    s = apply_env_overrides(Settings())  # bare defaults: no [ai.providers] from a wipit.toml

    assert s.ai.default_provider == "gemini"
    assert s.ollama.enabled is False
    providers = s.ai.provider_map(s.ollama)
    assert set(providers) == {"gemini"}  # no local provider at all
    gemini = providers["gemini"]
    assert gemini.type == "openai_compatible"
    assert gemini.base_url == config.GEMINI_BASE_URL
    assert gemini.model == config.GEMINI_DEFAULT_MODEL
    assert gemini.api_key_env == "GEMINI_API_KEY"
    for task in config.GENERATION_TASKS:
        assert s.ai.route(task) == ["gemini"]


def test_gemini_model_overrides(cloud_env):
    cloud_env.setenv("DEFAULT_AI_PROVIDER", "gemini")
    cloud_env.setenv("GEMINI_MODEL", "gemini-x-flash")
    cloud_env.setenv("GEMINI_FALLBACK_MODELS", "a, b")
    s = apply_env_overrides(Settings())
    assert s.ai.providers["gemini"].model == "gemini-x-flash"
    assert s.ai.providers["gemini"].fallback_models == ["a", "b"]


def test_gemini_rate_limits_from_env(cloud_env):
    cloud_env.setenv("DEFAULT_AI_PROVIDER", "gemini")
    s = apply_env_overrides(Settings())
    assert s.ai.providers["gemini"].rpd_limit == 250  # conservative default
    cloud_env.setenv("GEMINI_RPM_LIMIT", "300")
    cloud_env.setenv("GEMINI_RPD_LIMIT", "0")
    s = apply_env_overrides(Settings())
    assert s.ai.providers["gemini"].rpm_limit == 300
    assert s.ai.providers["gemini"].rpd_limit is None  # 0 = no WIPIT-side daily cap
    cloud_env.setenv("GEMINI_RPM_LIMIT", "lots")
    with pytest.raises(ValueError):
        apply_env_overrides(Settings())


def test_unknown_default_provider_is_refused(cloud_env):
    cloud_env.setenv("DEFAULT_AI_PROVIDER", "nope")
    with pytest.raises(ValueError):
        apply_env_overrides(Settings())


def test_disabled_ollama_client_never_touches_the_network(cloud_env, monkeypatch):
    import httpx
    from app.core.llm_client import OllamaClient, OllamaConnectionError
    from app.config import OllamaSettings

    monkeypatch.delenv("WIPIT_TESTING", raising=False)

    def boom(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(httpx, "Client", boom)

    client = OllamaClient(OllamaSettings(enabled=False))
    assert client.is_alive() is False
    assert client.list_models() == []
    with pytest.raises(OllamaConnectionError, match="turned off"):
        client.generate("hi")


def test_health_reports_healthy_with_gemini_key(cloud_env, monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    from app.core.ai import router as ai_router

    cloud_env.setenv("DEFAULT_AI_PROVIDER", "gemini")
    cloud_env.setenv("GEMINI_API_KEY", "test-key-not-real")
    s = apply_env_overrides(Settings())
    monkeypatch.setattr(main, "settings", s)
    monkeypatch.setattr(ai_router, "_router", ai_router.AIRouter(settings=s))
    monkeypatch.setattr(main, "_database_reachable", lambda: True)

    body = TestClient(main.app).get("/api/v1/health").json()
    assert body["status"] == "healthy"
    assert body["ai"] == {"mode": "cloud", "provider": "gemini", "model": config.GEMINI_DEFAULT_MODEL,
                          "connected": True, "cloud_by_default": True}
    assert body["ollama"]["connected"] is False
    assert "test-key-not-real" not in str(body)

    cloud_env.delenv("GEMINI_API_KEY")
    cloud_env.setenv("WIPIT_TESTING", "1")
    monkeypatch.setattr("app.core.ai.secrets._dotenv_value", lambda name: None)
    monkeypatch.setattr("app.core.ai.secrets._secrets_file", lambda path: __import__("pathlib").Path("/nonexistent"))
    body = TestClient(main.app).get("/api/v1/health").json()
    assert body["status"] == "degraded" and body["ai"]["connected"] is False


def test_hosted_default_model_is_flash_lite():
    assert config.GEMINI_DEFAULT_MODEL == "gemini-3.5-flash-lite"


def _cloud_settings(env):
    env.setenv("DEFAULT_AI_PROVIDER", "gemini")
    return apply_env_overrides(Settings())


def test_new_project_gets_cloud_ai_by_default_on_cloud_server(cloud_env, monkeypatch):
    from app.models import Project
    from app.services import settings_resolver, document_service

    s = _cloud_settings(cloud_env)
    monkeypatch.setattr(settings_resolver, "get_settings", lambda: s)
    monkeypatch.setattr(config, "get_settings", lambda: s)
    monkeypatch.setattr(document_service, "cloud_ai_on_by_default", lambda: config.cloud_ai_on_by_default(s))

    fresh = Project(id="p1", name="New", settings_json="{}")
    eff = settings_resolver.ProjectSettingsResolver.resolve(fresh)
    assert eff.cloud_documents_allowed is True and eff.cloud_commits_allowed is True

    # A PM's explicit "off" still wins.
    opted_out = Project(id="p2", name="Off", settings_json='{"cloud_documents_allowed": false, "cloud_commits_allowed": false}')
    eff = settings_resolver.ProjectSettingsResolver.resolve(opted_out)
    assert eff.cloud_documents_allowed is False and eff.cloud_commits_allowed is False

    # Onboarding drafts that never touched the AI-usage step read with cloud AI too.
    class _Q:
        def __init__(self, row): self.row = row
        def filter(self, *a): return self
        def first(self): return self.row
    class _Draft: draft_data = {"automation": {"preset": "BALANCED"}}
    class _DB:
        def query(self, *a): return _Q(_Draft())
    assert document_service.consent_for_scope(_DB(), None, "d1") == {"cloud_documents_allowed": True, "cloud_commits_allowed": True}


def test_laptop_install_keeps_cloud_ai_opt_in(cloud_env, monkeypatch):
    from app.models import Project
    from app.services import settings_resolver

    s = apply_env_overrides(Settings())
    monkeypatch.setattr(settings_resolver, "get_settings", lambda: s)
    eff = settings_resolver.ProjectSettingsResolver.resolve(Project(id="p3", name="Local", settings_json="{}"))
    assert eff.cloud_documents_allowed is False and eff.cloud_commits_allowed is False
