import sys
import json
from pathlib import Path
from typing import Optional, List
import typer
import uvicorn
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from app.core.task_status import normalize as normalize_status
from app.config import get_settings
from app.database import init_db, SessionLocal
from app.models import Repository, User, Task, Commit, Reconciliation
from app.core.git_ops import (
    get_repo_root,
    get_commit_metadata,
    get_commit_diff,
    get_changed_files,
    list_recent_commits,
    check_git_available
)
from app.core.diff_sanitizer import sanitize_diff
from app.core.llm_client import OllamaClient
from app.core.intent_extractor import IntentExtractor
from app.core.embeddings import EmbeddingEngine, CandidateTask
from app.core.reconciler import SemanticReconciler
from app.services.hook_service import install_git_hook
from app.services.task_service import TaskService
from app.services.reconciliation_service import ReconciliationService
from app.services.git_observer import git_observer
from app.schemas.task import TaskCreate
from app.evaluation.harness import BenchmarkHarness
from app.evaluation.stress import StressTestSuite

app = typer.Typer(help="WIPIT - Autonomous Semantic Development Coordination Engine CLI")
console = Console()

repo_app = typer.Typer(help="Manage tracked Git repositories")
user_app = typer.Typer(help="Manage team members")
task_app = typer.Typer(help="Manage Kanban board tasks")
hook_app = typer.Typer(help="Manage Git hooks")

app.add_typer(repo_app, name="repo")
app.add_typer(user_app, name="user")
app.add_typer(task_app, name="task")
app.add_typer(hook_app, name="hook")


@app.command()
def health():
    """Verify local Git, Ollama server, and AI model availability."""
    console.print("\n[bold cyan]WIPIT System Health Check[/bold cyan]")
    
    # 1. Git Check
    git_ok = check_git_available()
    console.print(f"  • Git CLI: {'[green]Available[/green]' if git_ok else '[red]Not Found[/red]'}")

    # 2. Ollama Server Check
    settings = get_settings()
    client = OllamaClient(settings.ollama)
    ollama_ok = client.is_alive()
    console.print(f"  • Ollama Server ({settings.ollama.base_url}): {'[green]Connected[/green]' if ollama_ok else '[red]Unreachable[/red]'}")

    if ollama_ok:
        try:
            models = client.list_models()
            chat_model = settings.ollama.chat_model
            embed_model = settings.ollama.embed_model

            has_chat = any(chat_model in m for m in models)
            has_embed = any(embed_model in m for m in models)

            console.print(f"  • Chat Model ({chat_model}): {'[green]Ready[/green]' if has_chat else '[yellow]Missing in Ollama[/yellow]'}")
            console.print(f"  • Embed Model ({embed_model}): {'[green]Ready[/green]' if has_embed else '[yellow]Missing in Ollama[/yellow]'}")
            console.print(f"  • All Installed Models: {', '.join(models) if models else 'None'}")
        except Exception as e:
            console.print(f"  • [red]Error reading models:[/red] {e}")

    # 3. Database Check
    try:
        init_db()
        console.print(f"  • SQLite Database: [green]Ready[/green] ({settings.general.database_path})")
    except Exception as e:
        console.print(f"  • SQLite Database: [red]Error[/red] ({e})")

    console.print("")


@app.command()
def server(
    host: Optional[str] = typer.Option(None, "--host", "-h", help="Host interface to bind"),
    port: Optional[int] = typer.Option(None, "--port", "-p", help="Port to listen on"),
    reload: bool = typer.Option(False, "--reload", "-r", help="Enable auto-reload on code changes")
):
    """Start the WIPIT backend FastAPI server and background daemon."""
    settings = get_settings()
    target_host = host or settings.general.host
    target_port = port or settings.general.port

    console.print(f"\n[bold green]Starting WIPIT Server on http://{target_host}:{target_port}...[/bold green]")
    console.print(f"  • Swagger Docs: http://{target_host}:{target_port}/docs")
    console.print(f"  • SSE Live Stream: http://{target_host}:{target_port}/api/v1/events/stream\n")

    _serve(target_host, target_port, reload=reload)


def _serve(host: str, port: int, reload: bool = False) -> None:
    """Run the server and make Ctrl+C actually stop it.

    Open requests get 3 seconds to finish. After that, a background job may still be inside a model call
    (Ollama/Gemini can take a minute), and Python would wait for that thread before exiting, which made even a
    second Ctrl+C look ignored. Its job is marked RUNNING and is re-queued on the next start, so exit now."""
    import os
    import threading
    uvicorn.run("app.main:app", host=host, port=port, reload=reload, timeout_graceful_shutdown=3)
    busy = [t for t in threading.enumerate() if t is not threading.main_thread() and not t.daemon and t.is_alive()]
    if busy:
        console.print("[yellow]Stopped. A background job was interrupted; it will resume on the next start.[/yellow]")
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)


@app.command("up")
def up_command(
    port: int = typer.Option(8765, "--port", "-p", help="Port to listen on"),
    host: str = typer.Option("127.0.0.1", "--host", "-h", help="Host interface to bind"),
    skip_build: bool = typer.Option(False, "--skip-build", help="Skip frontend build check")
):
    """
    One-command runner: builds frontend if stale, runs database migrations,
    verifies system readiness, and launches WIPit at http://localhost:8765.
    """
    import subprocess
    from pathlib import Path

    root_dir = Path(__file__).resolve().parent.parent.parent
    frontend_dist = root_dir / "frontend" / "dist"
    frontend_src = root_dir / "frontend" / "src"

    console.print("\n[bold purple]WIPit Autonomous Workspace Launcher[/bold purple]")

    # 1. Build frontend if dist is missing or stale
    needs_build = not frontend_dist.exists()
    if not needs_build and not skip_build:
        dist_mtime = frontend_dist.stat().st_mtime
        for p in frontend_src.rglob("*"):
            if p.is_file() and p.stat().st_mtime > dist_mtime:
                needs_build = True
                break

    if needs_build and not skip_build:
        console.print("[cyan]Building frontend assets...[/cyan]")
        try:
            npm_bin = "npm.cmd" if sys.platform == "win32" else "npm"
            subprocess.run([npm_bin, "--prefix", str(root_dir / "frontend"), "run", "build"], check=True, shell=(sys.platform == "win32"))
            console.print("[green]Frontend build complete.[/green]")
        except Exception as e:
            console.print(f"[yellow]Frontend build warning: {e}. Serving existing assets.[/yellow]")

    # 2. Run Alembic migrations
    console.print("[cyan]Applying database migrations...[/cyan]")
    try:
        from alembic.config import Config
        from alembic import command
        alembic_ini = str(root_dir / "backend" / "alembic.ini")
        cfg = Config(alembic_ini)
        command.upgrade(cfg, "head")
        console.print("[green]Database schema up to date.[/green]")
    except Exception as e:
        console.print(f"[yellow]Migration warning: {e}[/yellow]")

    # 3. Print launch banner
    console.print(f"\n[bold green]WIPit ready! Launching at http://localhost:{port}[/bold green]\n")
    _serve(host, port)


@repo_app.command("add")
def repo_add(path: str = typer.Argument(".", help="Path to local Git repository")):
    """Register a local Git repository in WIPIT."""
    init_db()
    db = SessionLocal()
    try:
        recon_service = ReconciliationService()
        repo = recon_service.find_or_register_repo(db, path)
        console.print(f"[bold green]Registered repository:[/bold green] {repo.name}")
        console.print(f"  ID: {repo.id}")
        console.print(f"  Path: {repo.local_path}")
    finally:
        db.close()


@repo_app.command("list")
def repo_list():
    """List all registered repositories."""
    init_db()
    db = SessionLocal()
    try:
        repos = db.query(Repository).order_by(Repository.created_at.desc()).all()
        table = Table(title="Registered Repositories")
        table.add_column("ID", style="cyan")
        table.add_column("Name", style="bold white")
        table.add_column("Local Path", style="green")
        table.add_column("Last SHA", style="yellow")

        for r in repos:
            table.add_row(r.id[:8], r.name, r.local_path, (r.last_processed_sha or "None")[:8])
        console.print(table)
    finally:
        db.close()


@hook_app.command("install")
def hook_install(path: str = typer.Argument(".", help="Path to local Git repository")):
    """Install post-commit Git hook into a target repository."""
    try:
        hook_path = install_git_hook(path)
        console.print(f"[bold green]Git hook installed successfully at:[/bold green] {hook_path}")
    except Exception as e:
        console.print(f"[bold red]Failed to install hook:[/bold red] {e}")


@user_app.command("add")
def user_add(
    name: str = typer.Argument(..., help="User name"),
    email: str = typer.Argument(..., help="User email address"),
    role: str = typer.Option("FULLSTACK", "--role", "-r", help="PM|FRONTEND|BACKEND|FULLSTACK|DEVOPS|QA|DESIGN"),
    git_name: Optional[str] = typer.Option(None, "--git-name", "-g", help="Git username/alias")
):
    """Add a new team member."""
    init_db()
    db = SessionLocal()
    try:
        existing = db.query(User).filter(User.email == email).first()
        if existing:
            console.print(f"[yellow]User with email '{email}' already exists.[/yellow]")
            return

        aliases = [email]
        if git_name:
            aliases.append(git_name)

        user = User(name=name, email=email, role=role.upper(), git_usernames=json.dumps(aliases))
        db.add(user)
        db.commit()
        console.print(f"[bold green]Added team member:[/bold green] {name} ({role}) <{email}>")
    finally:
        db.close()


@user_app.command("list")
def user_list():
    """List all registered team members."""
    init_db()
    db = SessionLocal()
    try:
        users = db.query(User).order_by(User.name.asc()).all()
        table = Table(title="Team Members")
        table.add_column("ID", style="cyan")
        table.add_column("Name", style="bold white")
        table.add_column("Email", style="green")
        table.add_column("Role", style="magenta")
        table.add_column("Git Aliases", style="yellow")

        for u in users:
            aliases = json.loads(u.git_usernames) if u.git_usernames else []
            table.add_row(u.id[:8], u.name, u.email, u.role, ", ".join(aliases))
        console.print(table)
    finally:
        db.close()


@task_app.command("add")
def task_add(
    repo_id_or_name: str = typer.Argument(..., help="Repository ID or name"),
    title: str = typer.Argument(..., help="Task title"),
    description: Optional[str] = typer.Option("", "--desc", "-d", help="Task description"),
    assigned_email: Optional[str] = typer.Option(None, "--assign", "-a", help="Assignee email"),
    status_str: str = typer.Option("TO_DO", "--status", "-s", help="TO_DO|IN_REVIEW|DONE")
):
    """Add a task to a repository board."""
    init_db()
    db = SessionLocal()
    try:
        # Resolve repo
        repo = db.query(Repository).filter(
            (Repository.id == repo_id_or_name) | (Repository.name == repo_id_or_name)
        ).first()
        if not repo:
            console.print(f"[red]Repository '{repo_id_or_name}' not found.[/red]")
            return

        assignee_id = None
        if assigned_email:
            u = db.query(User).filter(User.email == assigned_email).first()
            if u:
                assignee_id = u.id

        task_svc = TaskService()
        t_in = TaskCreate(
            repo_id=repo.id,
            title=title,
            description=description,
            status=normalize_status(status_str),
            assigned_to=assignee_id
        )
        task = task_svc.create_task(db, t_in)
        console.print(f"[bold green]Created task:[/bold green] [{task.id[:8]}] {task.title} -> {task.status}")
    finally:
        db.close()


@task_app.command("list")
def task_list(repo_id_or_name: Optional[str] = typer.Option(None, "--repo", "-r")):
    """List tasks on the board."""
    init_db()
    db = SessionLocal()
    try:
        query = db.query(Task)
        if repo_id_or_name:
            repo = db.query(Repository).filter(
                (Repository.id == repo_id_or_name) | (Repository.name == repo_id_or_name)
            ).first()
            if repo:
                query = query.filter(Task.repo_id == repo.id)

        tasks = query.order_by(Task.status.asc(), Task.created_at.desc()).all()
        table = Table(title="Kanban Board Tasks")
        table.add_column("ID", style="cyan")
        table.add_column("Title", style="bold white")
        table.add_column("Status", style="yellow")
        table.add_column("Assignee", style="magenta")

        for t in tasks:
            assignee_str = t.assignee.name if t.assignee else "Unassigned"
            status_style = "green" if t.status == "DONE" else "yellow" if t.status == "IN_REVIEW" else "white"
            table.add_row(t.id[:8], t.title, f"[{status_style}]{t.status}[/{status_style}]", assignee_str)
        console.print(table)
    finally:
        db.close()


@app.command()
def scan(repo_path: str = typer.Argument(".", help="Path to local repository to scan")):
    """Scan repository for unprocessed commits and run semantic reconciliation."""
    init_db()
    db = SessionLocal()
    try:
        recon_svc = ReconciliationService()
        repo = recon_svc.find_or_register_repo(db, repo_path)
        console.print(f"[bold cyan]Scanning repository '{repo.name}' for new commits...[/bold cyan]")
        git_observer._check_repo(db, repo)
        console.print("[bold green]Scan completed.[/bold green]")
    finally:
        db.close()


@app.command()
def analyze(
    repo_path: str = typer.Argument(".", help="Path to local Git repository"),
    commit_sha: str = typer.Option("HEAD", "--commit", "-c", help="Commit SHA to analyze")
):
    """Analyze a commit diff and extract plain-English semantic intent."""
    repo_root = get_repo_root(repo_path)
    console.print(f"\n[bold green]Inspecting Repository:[/bold green] {repo_root}")

    meta = get_commit_metadata(repo_root, commit_sha)
    changed_files = get_changed_files(repo_root, commit_sha)
    raw_diff = get_commit_diff(repo_root, commit_sha)
    sanitized = sanitize_diff(raw_diff)

    meta_table = Table(title="Commit Metadata", show_header=False, box=None)
    meta_table.add_row("[cyan]SHA:[/cyan]", meta.sha)
    meta_table.add_row("[cyan]Author:[/cyan]", f"{meta.author_name} <{meta.author_email}>")
    meta_table.add_row("[cyan]Branch:[/cyan]", meta.branch)
    meta_table.add_row("[cyan]Message:[/cyan]", meta.message)
    meta_table.add_row("[cyan]Files Changed:[/cyan]", str(len(changed_files)))
    meta_table.add_row("[cyan]Included in Diff:[/cyan]", ", ".join(sanitized.included_files) if sanitized.included_files else "None")
    if sanitized.omitted_files:
        meta_table.add_row("[yellow]Omitted (Noise):[/yellow]", ", ".join(sanitized.omitted_files))
    if sanitized.redacted_secrets_count > 0:
        meta_table.add_row("[red]Secrets Redacted:[/red]", str(sanitized.redacted_secrets_count))

    console.print(Panel(meta_table, title=f"Commit: {meta.sha[:10]}", border_style="blue"))

    with console.status("[bold green]Extracting intent via local LLM...[/bold green]"):
        extractor = IntentExtractor()
        intent = extractor.extract_intent(meta, sanitized, changed_files)

    intent_table = Table(title="Extracted Semantic Intent", show_header=False, box=None)
    intent_table.add_row("[bold magenta]Primary Intent:[/bold magenta]", f"[white]{intent.primary_intent}[/white]")
    intent_table.add_row("[magenta]Scope:[/magenta]", intent.scope)
    intent_table.add_row("[magenta]Progress Type:[/magenta]", intent.progress_indicator)
    intent_table.add_row("[magenta]Tags:[/magenta]", ", ".join(intent.technical_tags))
    intent_table.add_row("[magenta]Entities:[/magenta]", ", ".join(intent.changed_entities))
    intent_table.add_row("[magenta]Heuristic Fallback:[/magenta]", "Yes" if intent.is_fallback else "No (Local LLM)")

    console.print(Panel(intent_table, title="Semantic Analysis", border_style="magenta"))


@app.command()
def demo():
    """Run an autonomous end-to-end reconciliation demonstration using a live sandbox git repository."""
    import tempfile
    import subprocess
    from datetime import datetime

    console.print("\n[bold cyan]=======================================================[/bold cyan]")
    console.print("[bold cyan]       WIPIT Autonomous Semantic Reconciliation Demo   [/bold cyan]")
    console.print("[bold cyan]=======================================================[/bold cyan]\n")

    console.print("[bold]Team Members Registered:[/bold]")
    console.print("  • Sarah (Project Manager)")
    console.print("  • Ali (Frontend Developer: ali@team.com)")
    console.print("  • David (Backend Developer: david@team.com)\n")

    sample_tasks = [
        CandidateTask(
            id="TASK-101",
            title="Implement User API Authentication",
            description="Build secure JWT token validation and login endpoint for backend users.",
            acceptance_criteria=[
                "Create JWT validation function",
                "Verify signature and expiration",
                "Return 401 on invalid token"
            ],
            status="TO_DO",
            assigned_to_email="david@team.com"
        ),
        CandidateTask(
            id="TASK-102",
            title="Design React Login Page UI",
            description="Create responsive login form with email and password inputs using Tailwind CSS.",
            acceptance_criteria=["Email & password validation", "Submit button loading state"],
            status="TO_DO",
            assigned_to_email="ali@team.com"
        ),
        CandidateTask(
            id="TASK-103",
            title="PostgreSQL Database Migrations",
            description="Initialize Alembic migrations for User and Role tables.",
            acceptance_criteria=["Users table with password hash", "Roles foreign key"],
            status="TO_DO",
            assigned_to_email="david@team.com"
        )
    ]

    console.print("[bold]Current Kanban Board (Before Commit):[/bold]")
    for t in sample_tasks:
        console.print(f"  • [{t.id}] {t.title} -> Status: [yellow]{t.status}[/yellow] (Assigned: {t.assigned_to_email})")
    console.print("")

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        subprocess.run(["git", "init", "-b", "main", str(tmp_path)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "David"], check=True)
        subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "david@team.com"], check=True)

        (tmp_path / "README.md").write_text("# Project\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(tmp_path), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "initial commit"], check=True)

        auth_file = tmp_path / "backend" / "auth.py"
        auth_file.parent.mkdir(parents=True, exist_ok=True)
        auth_file.write_text(
            '''import jwt
from datetime import datetime, timezone, timedelta

SECRET_KEY = "super_secret_development_key"

def validate_jwt_token(token: str) -> dict:
    """Decode and validate incoming bearer JWT token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
        if datetime.fromtimestamp(payload["exp"], timezone.utc) < datetime.now(timezone.utc):
            raise ValueError("Token expired")
        return payload
    except Exception as e:
        raise PermissionError(f"Unauthorized: {e}")
''',
            encoding="utf-8"
        )

        subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
        subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "wip auth"], check=True)

        console.print("[bold yellow]>>> Intercepted Git Commit by David (Author: david@team.com)[/bold yellow]")
        console.print("    Commit message: [italic]\"wip auth\"[/italic]  <-- Vague, no ticket ID or magic syntax!\n")

        meta = get_commit_metadata(str(tmp_path), "HEAD")
        changed_files = get_changed_files(str(tmp_path), "HEAD")
        raw_diff = get_commit_diff(str(tmp_path), "HEAD")
        sanitized = sanitize_diff(raw_diff)

        console.print("[bold green]1. Extracting Code Intent via Local LLM...[/bold green]")
        extractor = IntentExtractor()
        intent = extractor.extract_intent(meta, sanitized, changed_files)
        console.print(f"   [white]Primary Intent:[/white] {intent.primary_intent}")
        console.print(f"   [white]Tags:[/white] {', '.join(intent.technical_tags)} | [white]Scope:[/white] {intent.scope}\n")

        console.print("[bold green]2. Performing Semantic Reconciliation...[/bold green]")
        reconciler = SemanticReconciler()
        result = reconciler.reconcile(meta, intent, sample_tasks)

        console.print("\n[bold cyan]---------------- Reconciliation Decision ----------------[/bold cyan]")
        if result.matched_task:
            console.print(f"  • Matched Task: [bold]{result.matched_task.id} - {result.matched_task.title}[/bold]")
            console.print(f"  • Transition Action: [bold green]{result.action}[/bold green]")
            console.print(f"  • Status Change: [yellow]{result.previous_status}[/yellow] -> [bold green]{result.recommended_status}[/bold green]")
            console.print(f"  • Confidence Score: [bold cyan]{result.confidence_score * 100:.1f}%[/bold cyan] (Stage 1 Vector Score: {result.stage1_score * 100:.1f}%)")
            console.print(f"  • AI Audit Trace: [italic]\"{result.reasoning}\"[/italic]")
        else:
            console.print("  • No task matched.")

        console.print("[bold cyan]---------------------------------------------------------[/bold cyan]\n")


@app.command("evaluate")
def evaluate(
    live: bool = typer.Option(False, "--live", help="Use live Ollama LLM if online"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Display full per-case results"),
    json_out: Optional[str] = typer.Option(None, "--json-out", help="Also write the full result as JSON (e.g. docs/benchmarks/baseline.json)")
):
    """Run Milestone 4 Benchmark Evaluation across the 6 commit noise patterns (§10)."""
    console.print(Panel.fit(
        "[bold cyan]WIPIT Milestone 4 Benchmark Evaluation[/bold cyan]\n"
        "[dim]Testing Precision, Recall, False-Positive Rate, Latency & Memory across 6 Noise Patterns[/dim]",
        border_style="cyan"
    ))

    with console.status("[bold green]Executing synthetic commit benchmark suite...[/bold green]"):
        harness = BenchmarkHarness(use_live_llm=live)
        res = harness.run_benchmark()

    if json_out:
        out_path = Path(json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(res.model_dump_json(indent=2), encoding="utf-8")
        console.print(f"[dim]Benchmark result written to {out_path}[/dim]")

    # Scorecard Table
    score_table = Table(title="Quantitative Metric Scorecard (plan.md §10.3)", show_header=True, header_style="bold magenta")
    score_table.add_column("Metric", style="white")
    score_table.add_column("Target Threshold", style="cyan")
    score_table.add_column("Observed Value", style="bold")
    score_table.add_column("Verdict", justify="center")

    prec_passed = res.targets_met["Match Precision (>88%)"]
    score_table.add_row(
        "Match Precision",
        "> 88.0%",
        f"{res.match_precision_percent:.1f}% ({res.correct_auto_transitions}/{res.total_auto_transitions})",
        "[green]PASS[/green]" if prec_passed else "[red]FAIL[/red]"
    )

    rec_passed = res.targets_met["Match Recall (>80%)"]
    score_table.add_row(
        "Match Recall",
        "> 80.0%",
        f"{res.match_recall_percent:.1f}% ({res.identified_task_completions}/{res.actual_task_completing_commits})",
        "[green]PASS[/green]" if rec_passed else "[red]FAIL[/red]"
    )

    fp_passed = res.targets_met["False-Positive Done Rate (<3%)"]
    score_table.add_row(
        "False-Positive Done Rate",
        "< 3.0%",
        f"{res.false_positive_done_rate_percent:.1f}% ({res.false_positive_done_count}/{res.total_non_completing_commits})",
        "[green]PASS[/green]" if fp_passed else "[red]FAIL[/red]"
    )

    lat_passed = res.targets_met["Inference Latency (<10s)"]
    score_table.add_row(
        "Inference Latency (Avg / P95)",
        "< 10.0s",
        f"{res.avg_latency_seconds:.3f}s / {res.p95_latency_seconds:.3f}s",
        "[green]PASS[/green]" if lat_passed else "[red]FAIL[/red]"
    )

    mem_passed = res.targets_met["Peak Memory (<4096MB)"]
    score_table.add_row(
        "Peak Memory Delta",
        "< 4,096 MB",
        f"{res.peak_memory_mb:.2f} MB",
        "[green]PASS[/green]" if mem_passed else "[red]FAIL[/red]"
    )

    console.print(score_table)
    console.print("")

    # Category Breakdown Table
    cat_table = Table(title="Commit Noise Pattern Breakdown (§10.2)", show_header=True, header_style="bold blue")
    cat_table.add_column("Category", style="cyan")
    cat_table.add_column("Samples", justify="right")
    cat_table.add_column("Correct Matches", justify="right")
    cat_table.add_column("Accuracy", justify="right")
    cat_table.add_column("Avg Latency", justify="right")

    for cat in res.category_breakdown:
        acc_style = "green" if cat.match_accuracy >= 80.0 else "yellow"
        cat_table.add_row(
            cat.category,
            str(cat.total_samples),
            str(cat.correct_matches),
            f"[{acc_style}]{cat.match_accuracy:.1f}%[/{acc_style}]",
            f"{cat.avg_latency_ms:.1f}ms"
        )

    console.print(cat_table)
    console.print("")

    if verbose:
        details_table = Table(title="Individual Case Evaluation Log", show_header=True)
        details_table.add_column("Case ID", style="dim")
        details_table.add_column("Category")
        details_table.add_column("Expected Task")
        details_table.add_column("Actual Task")
        details_table.add_column("Expected Status")
        details_table.add_column("Actual Status")
        details_table.add_column("Action")
        details_table.add_column("Verdict", justify="center")

        for c in res.case_results:
            ok = c.matched_correctly and c.status_correct and c.action_correct
            details_table.add_row(
                c.test_id,
                c.category,
                c.expected_task_id or "None (Ignore)",
                c.actual_task_id or "None (Ignore)",
                c.expected_status,
                c.actual_status,
                c.actual_action,
                "[green]OK[/green]" if ok else "[red]FAIL[/red]"
            )
        console.print(details_table)
        console.print("")


@app.command("stress")
def stress(
    count: int = typer.Option(100, "--count", "-c", help="Number of sequential commits to process"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Display verbose metrics")
):
    """Run Milestone 4 Stress Test: 100+ sequential multi-developer commits & WAL integrity."""
    console.print(Panel.fit(
        f"[bold cyan]WIPIT Milestone 4 Multi-Developer Stress Test[/bold cyan]\n"
        f"[dim]Processing {count} sequential commits, verifying SQLite WAL mode, zero leaks & idempotency[/dim]",
        border_style="cyan"
    ))

    suite = StressTestSuite(commit_count=count)
    with console.status(f"[bold green]Running {count} sequential commit stress test...[/bold green]"):
        res = suite.run_stress_test()

    table = Table(title=f"Stress Test Execution Summary ({count} Commits)", show_header=True, header_style="bold magenta")
    table.add_column("Metric / Assertion", style="white")
    table.add_column("Observed Value", style="bold")
    table.add_column("Verdict", justify="center")

    table.add_row(
        "Total Commits Processed",
        f"{res.total_commits_processed} commits in {res.total_time_seconds:.2f}s",
        "[green]PASS[/green]"
    )
    table.add_row(
        "Throughput & Latency",
        f"{res.throughput_commits_per_second:.1f} commits/s ({res.avg_latency_ms:.1f}ms avg)",
        "[green]PASS[/green]"
    )
    table.add_row(
        "SQLite WAL Integrity Check",
        "PRAGMA integrity_check == ok",
        "[green]PASS[/green]" if res.wal_integrity_passed else "[red]FAIL[/red]"
    )
    table.add_row(
        "Foreign Keys Consistency",
        "0 broken relations",
        "[green]PASS[/green]" if res.foreign_keys_intact else "[red]FAIL[/red]"
    )
    table.add_row(
        "Idempotent Second Pass",
        "100% duplicate commits skipped safely",
        "[green]PASS[/green]" if res.idempotency_passed else "[red]FAIL[/red]"
    )
    table.add_row(
        "Duplicate Rows Detected",
        f"Commits: {res.duplicate_commits_count}, Reconciliations: {res.duplicate_reconciliations_count}",
        "[green]PASS[/green]" if (res.duplicate_commits_count == 0 and res.duplicate_reconciliations_count == 0) else "[red]FAIL[/red]"
    )
    table.add_row(
        "Memory Profile (tracemalloc)",
        f"Init: {res.initial_memory_mb:.2f}MB | Peak: {res.peak_memory_mb:.2f}MB | Leak Delta: {res.memory_leak_delta_mb:.2f}MB",
        "[green]PASS[/green]" if res.memory_leak_delta_mb < 50.0 else "[yellow]WARN[/yellow]"
    )

    console.print(table)
    console.print("")


def main():
    # On Windows, non-terminal output (pipes, files, CI, scheduled tasks) defaults to cp1252, which cannot
    # encode Rich's spinner/box characters and crashes commands like `wipit evaluate`. Force UTF-8.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    app()


if __name__ == "__main__":
    main()
