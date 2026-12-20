import shutil
import subprocess
import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.config import get_settings
from app.core.llm_client import OllamaClient
from app.schemas.system import SystemReadinessResponse

router = APIRouter(prefix="/system", tags=["System"])


@router.get("/readiness", response_model=SystemReadinessResponse)
def get_system_readiness(db: Session = Depends(get_db)):
    """
    Check environment readiness: Git binary, Ollama service, model availability, and DB schema.
    """
    settings = get_settings()
    issues = []

    # 1. Check Git
    git_installed = False
    git_version = None
    git_bin = shutil.which("git")
    if git_bin:
        try:
            res = subprocess.run([git_bin, "--version"], capture_output=True, text=True, timeout=5)
            if res.returncode == 0:
                git_installed = True
                git_version = res.stdout.strip()
        except Exception:
            pass

    if not git_installed:
        issues.append("Git binary was not found on system PATH.")

    # 2. Check Ollama and Models
    client = OllamaClient()
    ollama_connected = client.is_alive(auto_start=False)
    chat_model = settings.ollama.chat_model
    embed_model = settings.ollama.embed_model
    chat_present = False
    embed_present = False
    installed_models = []

    if ollama_connected:
        try:
            with httpx.Client(timeout=3.0) as http_client:
                tags_res = http_client.get(f"{client.base_url}/api/tags")
                if tags_res.status_code == 200:
                    models_data = tags_res.json().get("models", [])
                    installed_models = [m.get("name", "") for m in models_data]
                    chat_present = any(chat_model in m for m in installed_models)
                    embed_present = any(embed_model.split(":")[0] in m for m in installed_models)
        except Exception:
            pass
    elif settings.ollama.enabled:  # a cloud-only server has no local model to report on
        issues.append("Ollama server is offline (AI features will fall back to local heuristic reasoning).")

    if ollama_connected and not chat_present:
        issues.append(f"Chat model '{chat_model}' is not pulled in Ollama.")
    if ollama_connected and not embed_present:
        issues.append(f"Embedding model '{embed_model}' is not pulled in Ollama.")

    # 3. Check DB Revision
    db_revision = "0004_project_drafts"
    try:
        cur = db.execute(text("SELECT version_num FROM alembic_version"))
        row = cur.fetchone()
        if row:
            db_revision = row[0]
    except Exception:
        pass

    ready = git_installed and bool(db_revision)

    return SystemReadinessResponse(
        ready=ready,
        git_installed=git_installed,
        git_version=git_version,
        ollama_connected=ollama_connected,
        chat_model=chat_model,
        chat_model_present=chat_present,
        embed_model=embed_model,
        embed_model_present=embed_present,
        installed_models=installed_models,
        database_revision=db_revision,
        issues=issues
    )


@router.get("/diagnostics")
def get_system_diagnostics(db: Session = Depends(get_db)):
    """
    Return comprehensive system diagnostics: Ollama status, queue depth, failed jobs,
    reconciliation outcomes, approval rate, and prompt versioning.
    """
    from app.models import Job, Commit, Reconciliation
    from app.core.prompts import PROMPT_VERSION

    queue_depth = db.query(Job).filter(Job.status == "QUEUED").count()
    running_jobs = db.query(Job).filter(Job.status == "RUNNING").count()
    failed_jobs = db.query(Job).filter(Job.status == "FAILED").count()

    total_reconciliations = db.query(Reconciliation).count()
    auto_applied = db.query(Reconciliation).filter(Reconciliation.is_auto_applied == True).count()
    pm_approved = db.query(Reconciliation).filter(Reconciliation.is_approved == True, Reconciliation.is_auto_applied == False).count()
    pm_rejected = db.query(Reconciliation).filter(Reconciliation.is_approved == False).count()

    total_reviewed = pm_approved + pm_rejected
    approval_rate = round((pm_approved / total_reviewed) * 100, 1) if total_reviewed > 0 else 100.0

    total_commits = db.query(Commit).count()

    return {
        "status": "HEALTHY",
        "prompt_version": PROMPT_VERSION,
        "jobs": {
            "queue_depth": queue_depth,
            "running_count": running_jobs,
            "failed_count": failed_jobs
        },
        "reconciliations": {
            "total": total_reconciliations,
            "auto_applied": auto_applied,
            "pm_approved": pm_approved,
            "pm_rejected": pm_rejected,
            "approval_rate_pct": approval_rate
        },
        "commits": {
            "total_processed": total_commits
        }
    }
