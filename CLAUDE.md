# WIPIT: notes for Claude

Local-first and hosted platform (Render + Supabase PostgreSQL + Cloudflare Pages) that turns PRDs into verified
requirements and planned tasks, then watches Git commits to reconcile progress and explain every AI decision.
The design plan is [docs/improve02.md](docs/improve02.md); [docs/SESSION_STATE.md](docs/SESSION_STATE.md) holds
earlier local-milestone notes (pre-hosting).

## Working agreements

- **Commits:** never commit, push or branch unless the user asks. They usually commit their own work.
- **Secrets:**
  - Never ask for, read, print or log API keys or secrets.
  - Keys (`GEMINI_API_KEY` / `WIPIT_GEMINI_API_KEY`, `RESEND_API_KEY`, `SMTP_PASSWORD`, `TURNSTILE_SECRET_KEY`,
    `WIPIT_GITHUB_CLIENT_SECRET`, `DATABASE_URL`, `WIPIT_JWT_SECRET`) come only from environment variables,
    `.env`, or `data/secrets.toml` (all gitignored) via `core/ai/secrets.py`. Never store them in SQLite or
    `wipit.toml`, log them, or return them from an API.
- **The user tests by hand:** "terminal output may say all good, but in reality things may not be working."
  For each reported issue:
  1. Reproduce it with real data or a running server.
  2. Find the root cause (check `data/logs/wipit.log` and the DB **read-only**).
  3. Fix it and add a regression test.
  4. Verify end to end.
  5. Report plainly what changed and what still needs the user's action, e.g. "restart the backend".
- **Don't touch the user's database.** Read it with `sqlite3.connect("file:data/wipit.db?mode=ro", uri=True)`.
  For live tests, run a server on a copy (see `docs/SESSION_STATE.md`).
- **Don't overwrite the user's own edits.** If a file changed on disk, build on it.

## Commands

```bash
python wipit.py server                     # backend :8765 (no auto-reload: restart after backend edits)
cd frontend && npm run dev                 # frontend :3000 (proxies /api to :8765)
python -m pytest backend/tests -q          # full backend suite (Postgres migration test skips unless WIPIT_TEST_PG_MIGRATIONS_URL is set)
cd frontend && npx tsc --noEmit            # type-check; `npm run build` for a full build
python backend/scripts/check_secrets.py    # verify no API keys are tracked by git
docker build -t wipit-api backend          # production API container image
```

- **Shell:** Windows with Git Bash. Use `PYTHONIOENCODING=utf-8` when printing non-ASCII from Python.
- **Patch scripts:** for multi-line edits, prefer the Edit tool or a Python script written to a file. Inline
  heredoc patch scripts have mangled `\n`/`\t` escapes here before.

## Architecture map

- **`backend/app/api/`:** FastAPI routers, gated by `authz.py` (per-project & per-draft authorization).
  - `understanding.py` (requirements, backlog, coverage, owner suggestions), `planning.py` (Planning v2)
  - `documents.py`, `decisions.py`, `auth.py` (email/password, verification codes, GitHub OAuth), `collab.py`
    (teams, invitations, notifications, `/my-tasks`, `/my-progress`)
  - `projects.py`, `repositories.py`, `tasks.py`, `commits.py`, `reconciliations.py`, `users.py`, `system.py`
- **`backend/app/services/`:**
  - `understanding_service.py` (Pass A extract, Pass B decompose, assignment, commit), `planning_service.py`
  - `document_service.py`, `decision_service.py` (`AIDecision` records), `reconciliation_service.py`
  - `collab_service.py`, `contributors_service.py`, `github_service.py`, `identity_resolver.py`,
    `email_verification.py`
  - `remote_repos.py` (URL probe/clone/re-clone/fetch for hosted repos), `git_observer.py`, `job_worker.py`
    (persistent FIFO queue with Postgres `FOR UPDATE SKIP LOCKED`)
  - `onboarding_service.py`, `project_deletion.py`, `radar_service.py`, `event_bus.py`
- **`backend/app/core/`:**
  - `ai/`: provider router (`DEFAULT_AI_PROVIDER=gemini` for cloud-only), consent, prompts, `secrets.py`
  - `ingestion/`, `understanding/` (`quotes.py`, `fallback.py`), `planning/`
  - `access.py`, `assignment.py`, `roles.py` (the one role list), `text_cleanup.py`, `security.py` (JWT &
    per-install token), `github.py`, `git_ops.py` (URL validation & credential redaction), `mailer.py` (Resend /
    SMTP), `turnstile.py`
- **`backend/alembic/versions/`:** migrations `0001`–`0018` (SQLite batch mode + PostgreSQL via `alembic/env.py`,
  which widens `alembic_version.version_num` to `VARCHAR(255)`). Add a new migration for schema changes.
- **Deployment & CI/CD:**
  - `backend/Dockerfile`, `backend/entrypoint.sh` (requires `DATABASE_URL` & `WIPIT_JWT_SECRET` in production,
    runs `alembic upgrade head`, launches `uvicorn` with `WEB_CONCURRENCY=1`), `backend/app/database.py` (SQLite
    locally, pooled PostgreSQL when `DATABASE_URL` is set), `backend/app/config.py` (`WIPIT_ENV=production`)
  - `.github/workflows/ci.yml` (PR checks) and `.github/workflows/deploy.yml` (`main` push: Postgres-backed
    tests, secret scan, benchmark gate, Docker build, Render hook, Cloudflare Pages for `wipit.dev` &
    `app.wipit.dev`)
- **`frontend/src/`:**
  - `App.tsx`: hash routing (`#/`, `#/home`, `#/signin`, `#/signup`, `#/workspace`), tabs, auth gate
  - `services/`: `api.ts` (`VITE_API_URL` or `/api/v1`), `session.ts`, `githubAuth.ts`, `sites.ts` (`wipit.dev`
    marketing vs `app.wipit.dev` app), `plan.ts`
  - `components/`: `Landing/`, `Auth/` (`AuthPage.tsx`, `Turnstile.tsx`, `VerifyEmail.tsx`), `Requirements/`
    (`ScopeFlow`), `Planning/`, `Onboarding/`, `Explain/WhyPanel.tsx`, `Layout/` (`AccountMenu.tsx`,
    `NotificationsBell.tsx`), `Team/ContributorsPanel.tsx`, `Views/` (`TeamsView.tsx`, `MyTasksView.tsx`,
    `MyProgressView.tsx`, etc.)
  - `utils/plainText.ts`: mirrors `text_cleanup.py`

## Invariants worth protecting

- **Every AI output is an `AIDecision`.** A signal value of `None` means "not available"; never invent
  numbers.
- **Trust:** SHADOW is the default. A pending suggestion moves a To Do card to In Review and nothing further: Done
  needs an approval (or AUTONOMOUS), rejecting sends the card back, and HEURISTIC results are never applied
  automatically. The UI words pending/rejected matches as suggestions (`utils/status.tsx`), never as done moves.
- **Requirement quotes stay verbatim.** Cleanup only applies to statements, titles and criteria.
- **Cloud consent is per project:** `cloud_documents_allowed` / `cloud_commits_allowed`. Opt-in on a laptop
  install; ON by default on a cloud-only server (`DEFAULT_AI_PROVIDER` set, see `config.cloud_ai_on_by_default`),
  where there is no local model. A PM's explicit "off" always wins.
- **Three task statuses:** `TO_DO IN_REVIEW DONE` in `core/task_status.py` and the frontend `TaskStatus`. Code
  landing for a task (partial work, or all of it off the tracked branch) means In Review; Done needs evidence for
  every criterion on the tracked branch or a person. Old names (`BACKLOG`, `IN_PROGRESS`) are read via
  `task_status.normalize`; migration `0017` converted stored rows.
- **The URL says where you are:** `#/workspace/projects/<id>/<tab>?task=<id>` and `#/workspace/my-tasks`, synced
  both ways in `App.tsx`. The session itself never goes in the URL.
- **One role list:** `PM FRONTEND BACKEND FULLSTACK DEVOPS QA DESIGN` in `core/roles.py` and the frontend
  `UserRole`. Keep them in sync.
- **Authorization & access (`api/authz.py` + `core/access.py`):** Per-project and per-draft access is enforced
  across routers (owners/PM/PO manage; plain members have read-only access to specific routes/assigned tasks;
  drafts belong to `created_by`). `WIPIT_TESTING=1` bypasses unless `WIPIT_TEST_SECURITY=1`.
- **Hosted vs local mode (`config.is_hosted()`):** Under `WIPIT_ENV=production`, local folder paths, folder
  browsing, and `git init` are refused (`remote_repos.py`); `git_observer` defaults to `"poll"` (120s, fetching
  and re-cloning wiped URL repos via `ensure_local_copy`); `WEB_CONCURRENCY` must stay `1` while SSE `event_bus`
  is in-process.
- **Sign-in & identity:** JWT (`WIPIT_JWT_SECRET` in production, random per run locally). On wipit.dev/app.wipit.dev the
  token lives in a host-only `__Host-` session cookie on app.wipit.dev; a parent-domain cookie carries only name,
  email and avatar for the landing page and is the shared "signed in" flag (sign-out on either site removes it, and
  the app drops a token without it). See `services/session.ts`. Elsewhere the token stays in `sessionStorage`. The
  API reads only the `Authorization` header, never a cookie.
  Email verification (`email_verification.py`) and Turnstile (`turnstile.py`) enable automatically when mail /
  Turnstile secrets are set; mock social auth stays off unless `WIPIT_ALLOW_MOCK_AUTH=1`. Commit credit uses
  verified identities (`github_service.py`, `identity_resolver.py`).
- **No tokens in URLs:** URLs land in access logs. The SSE stream opens with a one-time, 60 s ticket from
  `POST /events/ticket` (`core/stream_tickets.py`); `authz._token` reads only the `Authorization` header.
