# WIPit — Work In Progress.it

> **From PRDs to verified plans, and from Git commits to live project progress — with every AI decision explained.**

WIPit bridges Product Requirements Documents (PRDs), sprint planning, and actual codebase activity. It extracts verbatim-grounded requirements, builds phased engineering backlogs with suggested owners, and reconciles Git commits against acceptance criteria to keep Kanban boards accurate—locally with Ollama or hosted in the cloud.

---

## End-to-End Workflow

1. **Document Ingestion & Guardrails** — Upload `.md`, `.txt`, `.pdf`, or `.docx` specs (or paste text). Deterministic checks validate file types, extraction quality, and prompt-injection patterns before any model is called.
2. **Requirements Extraction (Pass A)** — Extracts structured requirements with **verbatim source quotes** checked against the document (`VERIFIED`, `VERIFIED_FUZZY`, or `UNVERIFIED`), plus open questions.
3. **Planning & Backlog Decomposition (Pass B / Planning v2)** — Turns confirmed requirements into project phases, features, task proposals with acceptance criteria, dependency links, schedule feasibility checks, and explainable owner suggestions.
4. **Git Commit Observation & Reconciliation** — Watches local repos (post-commit hook or daemon) and remote Git URLs (periodic fetch/poll). Combines diff sanitization, heuristics/embeddings, and LLM verification to match commits to tasks and acceptance criteria.
5. **Explainable `AIDecision` Audit Trail** — Every requirement extraction, task decomposition, owner assignment, and commit match records an `AIDecision` with confidence scores, evidence (quotes or diff hunks), alternatives considered, engine/model, and prompt version—inspectable in the **Why?** panel.
6. **Team Collaboration & Role-Based Views** — Supports teams, email/in-app invitations, real-time SSE notifications, **My Tasks** / **My Progress** member views, and GitHub OAuth identity linking for accurate commit attribution.

---

## Autonomy & Trust Levels

Every project chooses a trust level during onboarding (changeable anytime in Project Settings):

| Mode | What happens automatically |
|---|---|
| **Shadow** *(default)* | Nothing is marked Done automatically. A task with a suggestion waits in **In Review** until the PM accepts or rejects it in the **Reviews** inbox. |
| **Assisted** | Moves tasks to **In Progress** when commit confidence clears the threshold; completion/review still require approval. |
| **Autonomous** | Applies confident progress and completion updates on the tracked default branch automatically. |

Guardrails across every mode:
- **Rule-based fallback (`HEURISTIC`) results are never auto-applied**—they are always flagged for human review.
- **Reassignment is never automatic.**
- **Every automated move is reversible** and logged to the activity feed.
- WIPit only suggests promoting trust levels after sustained PM agreement (90%+ across 30+ confident decisions).

---

## Tech Stack

- **Backend:** Python 3.11+ (3.12 in Docker), FastAPI, SQLAlchemy 2, Alembic (`0001`–`0015`), persistent `jobs` FIFO worker, Server-Sent Events (SSE)
- **Databases:** SQLite (WAL mode) for local installs; PostgreSQL (e.g., Supabase) for hosted deployments
- **AI Providers:** Local [Ollama](https://ollama.com/) (`phi4-mini:latest` + `bge-m3:latest` by default) and/or OpenAI-compatible cloud providers (e.g., Google Gemini `gemini-3.5-flash-lite`)
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, GSAP
- **Auth & Security:** Per-project/draft RBAC (`authz.py`), PyJWT + bcrypt, optional GitHub OAuth, Cloudflare Turnstile, email verification (Resend / SMTP), secret redaction in diffs

---

## Quick Start (Local Development)

### 1. Prerequisites
- **Python 3.11+** (3.12 recommended)
- **Node.js 20+** & npm
- **Git CLI**
- **Ollama** (for local AI, optional if using cloud AI):
  ```bash
  ollama pull phi4-mini:latest
  ollama pull bge-m3:latest
  ```

### 2. Install Dependencies & Check Readiness
```bash
pip install -r backend/requirements.txt
cd frontend && npm install && cd ..

# Verify Git, Ollama models, and database readiness
python wipit.py health
```

### 3. Run WIPit
**Option A — Single-command launcher** (builds frontend if needed, runs migrations, serves on `:8765`):
```bash
python wipit.py up
```

**Option B — Separate backend + Vite dev server** (recommended during active frontend development):
```bash
# Terminal 1: API server on http://127.0.0.1:8765 (Swagger UI at /docs)
python wipit.py server

# Terminal 2: Vite dev server on http://localhost:3000 (proxies /api to :8765)
cd frontend && npm run dev
```

---

## AI Configuration & Privacy

- **Local-first by default:** On a laptop install (`WIPIT_ENV=local`), local Ollama handles everything unless you configure a cloud provider in `wipit.toml` and grant per-project consent (`cloud_documents_allowed` and `cloud_commits_allowed` are **opt-in**).
- **Cloud-only server mode:** Setting `DEFAULT_AI_PROVIDER=gemini` with `GEMINI_API_KEY` disables local Ollama completely, routes generation tasks to Gemini, and defaults per-project cloud consent to ON (projects can still opt out).
- **Secret handling:** API keys (`GEMINI_API_KEY` / `WIPIT_GEMINI_API_KEY`, `RESEND_API_KEY`, `TURNSTILE_SECRET_KEY`, `WIPIT_GITHUB_CLIENT_SECRET`, etc.) are read only from environment variables, `.env`, or `data/secrets.toml` (gitignored). They are never stored in `wipit.toml` or the database, logged, or returned by any API.

---

## Hosted Deployment (Docker / Render + Supabase + Cloudflare Pages)

WIPit includes production packaging and CI/CD (`.github/workflows/deploy.yml`):
- **Backend Container:** `backend/Dockerfile` + `backend/entrypoint.sh` (non-root user, `git` installed, runs `alembic upgrade head`, health check at `/api/v1/health`, `uvicorn` with `WEB_CONCURRENCY=1` for the in-process SSE event bus).
- **Frontend Hosting:** Built with `VITE_API_URL` pointing to your API base (e.g., `https://api.wipit.dev/api/v1`). Supports separate marketing (`wipit.dev`) and app (`app.wipit.dev`) origins via `frontend/src/services/sites.ts`.

### Key Production Environment Variables (Backend)
| Variable | Purpose |
|---|---|
| `WIPIT_ENV` | Set to `production` to enable production CORS/host defaults, URL-only repo mode, and remote git polling (`120s` default). |
| `DATABASE_URL` | PostgreSQL connection string (e.g., Supabase). Required in production. |
| `WIPIT_JWT_SECRET` | Persistent JWT signing secret. Required in production. |
| `DEFAULT_AI_PROVIDER` | Set to `gemini` for cloud-only AI (disables Ollama). |
| `GEMINI_API_KEY` | Gemini API key (optional overrides: `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`). |
| `WIPIT_GITHUB_CLIENT_ID` / `WIPIT_GITHUB_CLIENT_SECRET` | Enables GitHub OAuth sign-in and verified commit identity linking. |
| `RESEND_API_KEY` *(or `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`)* | Enables email verification codes and teammate invite emails (`WIPIT_EMAIL_FROM` optional). |
| `TURNSTILE_SITE_KEY` / `TURNSTILE_SECRET_KEY` | Enables Cloudflare Turnstile verification on sign-up. |
| `WIPIT_ALLOWED_ORIGINS` / `WIPIT_ALLOWED_HOSTS` | Optional extra comma-separated CORS origins and allowed `Host` headers. |

> Note: On Render or similar ephemeral containers, mount a persistent disk at `/app/data` if you want cloned remote repositories (`data/repos/`) and the install token (`data/.wipit_token`) to persist across deploys. Otherwise, `remote_repos.ensure_local_copy()` automatically re-clones missing URL repositories on demand.

---

## CLI Commands

```bash
python wipit.py health                                  # Check Git, Ollama, and DB status
python wipit.py up                                      # Build frontend, migrate DB, and start server
python wipit.py server                                  # Start FastAPI server + background workers (:8765)
python wipit.py repo add "/path/to/repo"                # Register a local Git repository
python wipit.py repo list                               # List registered repositories
python wipit.py hook install "/path/to/repo"            # Install post-commit Git hook
python wipit.py user add "David" "david@team.com" --role BACKEND
python wipit.py task add "repo-name" "Build JWT Auth" --desc "Verify tokens"
python wipit.py task list                               # List tasks
python wipit.py scan "/path/to/repo"                    # Scan repository commits
python wipit.py analyze "/path/to/repo" --commit HEAD   # Inspect semantic intent of a commit
python wipit.py demo                                    # Run live commit reconciliation demo
```

---

## Testing & Verification

```bash
# Backend unit, API, authz, and migration tests
python -m pytest backend/tests -q

# PostgreSQL migration test (uses a throwaway database; drops and recreates public schema)
WIPIT_TEST_PG_MIGRATIONS_URL="postgresql+psycopg2://postgres:test@localhost:5432/postgres" python -m pytest backend/tests/test_migrations_postgres.py

# Secret scan & reconciliation benchmark gate
python backend/scripts/check_secrets.py
python wipit.py evaluate --json-out /tmp/current.json
python backend/scripts/check_benchmark.py docs/benchmarks/baseline.json /tmp/current.json

# Frontend type-check and production build
cd frontend && npx tsc --noEmit && npm run build
```

---

## Project Structure

```text
WIPIT/
├── backend/
│   ├── alembic/             # Migrations 0001–0015 (SQLite batch mode & PostgreSQL)
│   ├── app/
│   │   ├── api/             # FastAPI routers (auth, authz, collab, understanding, planning, documents, ...)
│   │   ├── core/            # AI router, ingestion, understanding, planning, reconciler, security, mailer, turnstile
│   │   ├── models/          # SQLAlchemy models
│   │   ├── schemas/         # Pydantic schemas
│   │   ├── services/        # Job worker, SSE event bus, git observer, remote_repos, collab, verification
│   │   ├── cli.py           # Typer CLI
│   │   ├── config.py        # TOML & environment configuration
│   │   ├── database.py      # SQLite WAL & pooled PostgreSQL engine + Alembic runner
│   │   └── main.py          # FastAPI app, security middleware, health/session, SPA fallback
│   ├── scripts/             # check_secrets.py, check_benchmark.py, bench_local.py
│   ├── tests/               # Pytest suite
│   ├── Dockerfile           # Multi-stage production container
│   ├── entrypoint.sh        # Prod env checks, Alembic upgrade, Uvicorn startup
│   └── requirements.txt
├── frontend/
│   ├── public/              # Static assets & landing visuals
│   ├── src/
│   │   ├── components/      # Landing, Auth, Board, Planning, Requirements, Onboarding, Explain, Team, Views
│   │   ├── hooks/           # useSSE real-time stream hook
│   │   ├── services/        # api.ts, session.ts, githubAuth.ts, sites.ts, plan.ts
│   │   ├── types/           # TypeScript types & RBAC helpers
│   │   ├── utils/           # plainText.ts & shared helpers
│   │   └── App.tsx          # Hash router, workspace tabs, auth gate
│   ├── package.json
│   └── vite.config.ts
├── .github/workflows/       # ci.yml (PRs) and deploy.yml (main -> Render + Cloudflare Pages)
├── docs/                    # Architecture plans (plan.md, improve01.md, improve02.md, plan_planning_v2.md) & benchmarks
├── wipit.py                 # Top-level CLI entry point
└── wipit.toml               # Local engine & AI routing configuration
```

---

## Documentation & License

- [`docs/improve02.md`](./docs/improve02.md) — Core workflow, trust levels, and explainability design
- [`docs/plan_planning_v2.md`](./docs/plan_planning_v2.md) — Phased planning & scheduling design
- [`docs/improve01.md`](./docs/improve01.md) — Platform hardening (migrations, durable jobs, security, onboarding)
- [`docs/plan.md`](./docs/plan.md) — Original architectural blueprint
- [`LICENSE`](./LICENSE) — MIT License
