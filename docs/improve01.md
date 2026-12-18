# WIPIT: Comprehensive Architecture & Experience Improvement Plan

**Document:** `docs/improve01.md`  
**Status:** Approved Blueprint for Execution (rev. 2: gaps from the review closed, see §9)  
**Context:** Derived from the senior architectural review (`docs/plan01.md`) and project direction decisions.

---

## 1. Executive Summary & Core Architectural Vision

WIPIT is an autonomous, git-native project intelligence workspace. Its core promise is simple: **developers write code, while WIPIT autonomously handles task tracking, acceptance criteria verification, and documentation.**

### Key Architectural Decisions (User Aligned)
1. **Single-Operator PM Workstation:** WIPIT runs locally on the Project Manager's machine as a 100% local, air-gapped system. Team members are recorded as developer entities with Git identities. No multi-tenant authentication, password management, or cloud infrastructure is required.
2. **Flexible Multi-Repo Architecture:** A project workspace can track one or more Git repositories (`ProjectRepository` relation), while keeping a frictionless 1-repo onboarding flow as the primary path.
3. **Progressive Team Onboarding:** Minimal setup at genesis (Name, Email, Role, Git Username/Alias), prefilled in 1 click from Git commit history. Detailed attributes (seniority, skills, capacity, past domains) are enriched later without blocking launch.
4. **Pragmatic Modernization:** Focus on high-impact architectural fixes and UX workflows. No migration to Postgres; no full framework rewrites.
5. **Incremental Frontend Foundation (clarification of #4):** Adding React Router, TanStack Query and generated API types is *incremental*: existing components keep working and are migrated view by view. This is not a rewrite; it is the minimum needed so the new onboarding flow, job progress and live board are not built on top of the 600-line `App.tsx` state container.

### Definition of "done" for this plan
A PM can go from "Create project" to a live board (repo connected and verified, team mapped to Git identities, backlog ingested, automation policy chosen) in one sitting, with **nothing left to configure afterwards**. From then on, every commit is reflected on the board in real time, using that project's own settings.

---

## 2. Defect Remediation Matrix (Confirmed Architectural Deficiencies)

| ID | Severity | Confirmed Defect | Architectural Remedy | Phase |
|:---|:---|:---|:---|:---|
| **D1** | **High** | **Project settings are never applied.** Reconciler only reads global `wipit.toml`; per-project thresholds, `auto_transition_enabled`, `tracked_branches` in SQLite are ignored. | `ProjectSettingsResolver` produces typed `EffectiveSettings` (global config + project overrides) injected into every reconciliation run. `auto_transition_enabled=false` downgrades every `AUTO_APPLY` to `FLAG_FOR_REVIEW`. | 1 |
| **D2** | **High** | **Git aliases ignored in affinity.** Author matching checks only `assignee.email`. | `git_identities` table mapping emails / usernames / names to a team member; affinity resolves the commit author through it. | 1 |
| **D3** | **High** | **Task candidates filtered by repo, not project.** Projects sharing a repo cross-contaminate; branch awareness uses `repo.default_branch`, not project tracked branches. | Resolve commit → repo → project(s) via `project_repositories`; scope candidates by `Task.project_id`; skip projects whose `tracked_branches` don't include the commit branch. | 1 |
| **D4** | **Med-High** | **SSE EventSource reconnects on every render** (`useSSE` depends on an unstable `callbacks` object). | Keep callbacks in `useRef`, open one EventSource per app lifetime, `Last-Event-ID` replay. | 2 |
| **D5** | **Med** | **Event payload mismatch.** `{id, status}` (tasks.py) vs `{task_id, new_status}` (reconciler); `reconciliation_created` is listened for but never published. | Single typed envelope `{event_id, event_type, project_id, entity_type, entity_id, data, timestamp}` used by every publisher; publish `reconciliation_created`. | 2 |
| **D6** | **Med** | **Non-atomic project onboarding** (5 sequential client calls, failures swallowed in `console.warn`). | `POST /api/v1/projects/onboard` with explicit transaction boundaries and compensation for filesystem side effects (§6.3). | 3 |
| **D7** | **Med** | **Silent git initializations.** Clone failures fall back to an empty `git init`; non-repo folders get `git init` without consent. | Repo endpoints return explicit states (`NOT_A_REPO`, `CLONE_FAILED{reason}`); `git init` only with `init_if_missing=true` from an explicit UI confirmation. | 3 |
| **D8** | **Med** | **Heavy LLM & git work blocks HTTP requests** under a global lock with 120s timeout; PRD commit embeds tasks one by one. | Persistent `jobs` table + single asyncio worker; endpoints return `202` + job id; batched embeddings. | 2 |
| **D9** | **Med** | **Unauthenticated local API with CORS `*`.** Any website open in the PM's browser can call `localhost:8765`, list the filesystem (`/repositories/fs`), trigger `git init`, read all data. | Origin allow-list, Host-header check (DNS-rebinding), per-install token required on all `/api` routes (§5, Phase 1). | 1 |
| **D10** | **Low-Med** | **Fallback heuristic judge hardcoded to benchmark keywords** (`stripe`, `redis`, …). | Lexicon generated from project archetype keywords + task titles/criteria (cached per project, refreshed on task change). | 1 |
| **D11** | **Low** | **Discovered Git authors are discarded** (wizard shows only a count). | Prefill onboarding roster from `list_repo_authors`, grouped by probable identity, 1-click confirm. | 3 |

---

## 3. Data Model & Database Evolution

WIPIT introduces **Alembic** migrations to replace the ad-hoc `PRAGMA` patching in `database.py`.

```mermaid
erDiagram
    PROJECT ||--o{ PROJECT_REPOSITORY : tracks
    REPOSITORY ||--o{ PROJECT_REPOSITORY : belongs_to
    PROJECT ||--o{ PROJECT_MEMBER : has
    USER ||--o{ PROJECT_MEMBER : participates
    USER ||--o{ GIT_IDENTITY : identified_by
    USER ||--o{ USER_SKILL : has
    PROJECT ||--o{ TASK : scopes
    TASK ||--o{ RECONCILIATION : reconciles
    COMMIT ||--o{ RECONCILIATION : produces
    PROJECT ||--o{ ACTIVITY_LOG : logs
    PROJECT ||--o| ONBOARDING_DRAFT : resumes
    JOB }o--o| PROJECT : processes
```

### 3.1 Key Schema Modifications

#### 1. `ProjectRepository` (Flexible Multi-Repo Link), Phase 1
```python
class ProjectRepository(Base):
    __tablename__ = "project_repositories"

    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    repo_id = Column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), primary_key=True)
    is_primary = Column(Boolean, default=True)
    tracked_branches = Column(JSON, default=list)   # empty = repo default branch only
    hook_installed = Column(Boolean, default=False)
    hook_verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
```
`Project.repo_id` stays for one release as a read-only compatibility column (kept in sync with the primary link) and is dropped in Phase 5.

#### 2. `GitIdentity` (Multi-Alias Author Matching), Phase 1
```python
class GitIdentity(Base):
    __tablename__ = "git_identities"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    identity_type = Column(String(20))  # "EMAIL" | "USERNAME" | "NAME"
    identity_value = Column(String(255), nullable=False)  # stored lower-cased / trimmed
    is_primary = Column(Boolean, default=False)

    __table_args__ = (UniqueConstraint("identity_type", "identity_value", name="uq_git_identity"),)
```
The unique constraint makes sure one Git identity maps to exactly one person. `User.git_usernames` becomes deprecated (read-only, dropped in Phase 5).

#### 3. `ProjectMember` (Project-Scoped Team Allocation), Phase 1 (table) / Phase 3 (UI)
```python
class ProjectMember(Base):
    __tablename__ = "project_members"

    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    project_role = Column(String(50), default="FULLSTACK")  # FRONTEND, BACKEND, FULLSTACK, DEVOPS, PM, QA, DESIGN
    allocation_pct = Column(Integer, default=100)
    capacity_pts_per_week = Column(Integer, nullable=True)  # null = not yet specified (progressive)
    joined_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
```
Assignment, smart assignment and the Team view only consider **members of the project**, no longer every global user.

#### 4. `Task` Decoupling, Phase 1
- `Task.project_id` becomes the **primary scope** (mandatory, `NOT NULL` after backfill).
- `Task.repo_id` becomes **nullable**. It is set when a commit from a repo is first reconciled to the task, or explicitly by the PM. Tasks can now be created before any repo is connected (unblocks backlog-first onboarding).

#### 5. `ActivityLog` (Unified Audit Trail & SSE Recovery), Phase 1 (table) / Phase 2 (use)
```python
class ActivityLog(Base):
    __tablename__ = "activity_log"

    event_id = Column(Integer, primary_key=True, autoincrement=True)   # monotonic → SSE Last-Event-ID
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    event_type = Column(String(50), nullable=False)
    entity_type = Column(String(30), nullable=False)   # TASK | COMMIT | RECONCILIATION | PROJECT | MEMBER | JOB
    entity_id = Column(String(64), nullable=False)
    actor = Column(String(50), default="SYSTEM")       # SYSTEM | PM | user_id
    data = Column(JSON, default=dict)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), index=True)
```
Every event published on the event bus is written here first. The SSE stream and the Activity Feed both read from it.

#### 6. `Job` (Background Work Queue), Phase 2
```python
class Job(Base):
    __tablename__ = "jobs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    job_type = Column(String(50), nullable=False)   # PROCESS_COMMIT | SCAN_REPO | PARSE_PRD | EMBED_TASKS | IMPORT_HISTORY | INFER_EXPERTISE
    project_id = Column(String(36), nullable=True, index=True)
    dedupe_key = Column(String(128), nullable=True, unique=True)   # e.g. "commit:<sha>" → idempotent enqueue
    payload = Column(JSON, default=dict)
    status = Column(String(20), default="QUEUED", index=True)   # QUEUED | RUNNING | SUCCEEDED | FAILED
    progress = Column(Float, default=0.0)
    progress_message = Column(String(255), nullable=True)
    result = Column(JSON, nullable=True)
    error = Column(Text, nullable=True)
    attempts = Column(Integer, default=0)
    created_at / started_at / finished_at = Column(DateTime, ...)
```

#### 7. `OnboardingDraft` (Resumable Setup), Phase 3
`project_drafts(id, current_step, data JSON, created_at, updated_at)`. The wizard saves after every step. Closing the browser mid-setup and reopening resumes the draft (shown on the Projects Hub as "Continue setup"). The draft is deleted when the onboard transaction succeeds.

#### 8. Typed `ProjectSettings` schema, Phase 1
`Project.settings_json` stays as storage but is read and written **only** through a Pydantic `ProjectSettings` model (versioned with `schema_version`). Unknown keys are rejected at the API. Fields:
`automation_preset`, `auto_transition_enabled`, `auto_transition_threshold`, `review_flag_threshold`, `author_affinity_boost`, `top_k_candidates`, `review_owner_user_id`.

#### 9. Team profile enrichment, Phase 4
- `users` gains nullable: `title`, `seniority` (`JUNIOR|MID|SENIOR|LEAD`), `years_experience`, `timezone`, `notes`.
- `skills(id, name, category)` + `user_skills(user_id, skill_id, proficiency [1-4], source [MANUAL|INFERRED], confirmed bool)`.
- `user_domains(user_id, domain)` for past domain experience (Fintech, Auth, Mobile…).

#### 10. Deferred (see §8, not part of Phases 1–5)
`epics`, `milestones`, `sprints`, and a `task_dependencies` join table replacing the JSON `blocked_by`/`blocks` columns.

### 3.2 Migration & Backfill Strategy (existing installs must not lose data)
1. **Baseline revision `0001_baseline`** reproduces the *current* schema exactly, including the columns added by the PRAGMA patches.
2. **Bootstrapping in `init_db()`:**
   - If the DB has tables but no `alembic_version` → run the legacy PRAGMA patch once (so every existing DB matches the baseline), then `alembic stamp 0001_baseline`.
   - Then always run `alembic upgrade head`.
   - The PRAGMA code is deleted after this.
3. **`0002_multi_repo_members_identities`** creates the new tables and backfills:
   - `Project.repo_id` → one `project_repositories` row (`is_primary=True`, `tracked_branches=[project.default_branch]`).
   - `users.email` + every `git_usernames` entry → `git_identities` (dedupe, lower-case).
   - **Every existing user → `project_members` of every existing project** with `project_role = users.role`. This preserves today's behaviour, where everyone is assignable everywhere.
   - Tasks with `project_id IS NULL` → the project linked to their repo, else the first project; then make the column `NOT NULL`.
   - Existing `projects.settings_json` → validated through `ProjectSettings`; invalid keys dropped with a log warning.
4. **SQLite caveat:** column-type and nullability changes need Alembic batch mode (`render_as_batch=True`, configured in `env.py`).
5. **Backup:** `init_db()` copies `wipit.db` → `wipit.db.bak-<revision>` before any upgrade.
6. **Tests:** a migration test runs `upgrade head` against a fixture DB produced by the *current* code (checked into `backend/tests/fixtures/legacy_wipit.db`) and asserts row counts and backfilled relations. Test conftest switches from `create_all` to `upgrade head`, so tests run the real migrations.

### 3.3 API Surface Changes

| Area | New / changed endpoints | Phase |
|---|---|---|
| Project repos | `GET/POST /projects/{id}/repositories`, `PATCH/DELETE /projects/{id}/repositories/{repo_id}` (tracked branches, primary) | 1 |
| Members | `GET/POST /projects/{id}/members`, `PATCH/DELETE /projects/{id}/members/{user_id}` | 1 |
| Identities | `GET/POST/DELETE /users/{id}/identities`; `POST /users/merge` (merge two people found in Git) | 1 |
| Settings | `GET/PUT /projects/{id}/settings` now typed (`ProjectSettings`), returns `effective` + `source` per field | 1 |
| Session | `GET /api/v1/session` → token for the SPA (origin-checked) | 1 |
| Jobs | `GET /jobs?project_id&status`, `GET /jobs/{id}`; `/hooks/commit`, `/repositories/{id}/scan`, `/prd/parse` return `202 {job_id}` | 2 |
| Events | `GET /events/stream?project_id=…` supports `Last-Event-ID`; `GET /activity?project_id&before_event_id` | 2 |
| System | `GET /system/readiness` (git, Ollama, models present, DB revision, hook endpoint reachable) | 3 |
| Repo validation | `POST /repositories/validate` returns `{state: OK|NOT_A_REPO|NOT_FOUND|CLONE_FAILED, default_branch, branches[], authors[], detected_stack[]}` | 3 |
| Onboarding | `POST/GET/PUT/DELETE /projects/drafts[/{id}]`; `POST /projects/onboard` | 3 |
| Team intel | `GET /projects/{id}/members/{user_id}/expertise`, `GET /projects/{id}/workload` | 4 |

Old endpoints (`/users` global list, `Project.repo_id` in payloads) stay working until Phase 5, then are removed.

---

## 4. Event & Job Architecture (Target)

```
git post-commit hook ──┐
polling observer ──────┼──► enqueue(PROCESS_COMMIT, dedupe_key="commit:<sha>") ──► jobs table
manual "Scan" button ──┘                                                            │
PRD upload / AI scaffold ──► enqueue(PARSE_PRD)                                     ▼
task create/update ──► enqueue(EMBED_TASKS)                     single asyncio JobWorker
                                                                (replaces ReconciliationService._lock)
                                                                     │
                       ActivityLog (append, event_id++) ◄────────────┤ progress + results
                                │                                    │
                                ▼                                    ▼
                       EventBus.publish(envelope) ──► SSE /events/stream ──► TanStack Query cache
```

**Worker rules:**
- One worker processes jobs in FIFO order, so commits are applied in order. This replaces the global lock.
- Blocking git/LLM calls run via `asyncio.to_thread`.
- On startup, jobs left `RUNNING` (because the process crashed) are reset to `QUEUED`.
- Failed jobs retry up to 3 times with backoff (`attempts`), then go to `FAILED` with an error that is visible in the UI.
- `dedupe_key` makes hook + poller + manual scan of the same commit safe.

---

## 5. Local Security Baseline (D9 detail)

| Control | Implementation |
|---|---|
| Origin allow-list | CORS `allow_origins` = `http://localhost:3000`, `http://127.0.0.1:3000` (Vite dev), `http://localhost:8765`, `http://127.0.0.1:8765` (served build). Configurable in `wipit.toml [security].allowed_origins`. |
| DNS-rebinding guard | Middleware rejects requests whose `Host` header is not `localhost`/`127.0.0.1` at the configured port. |
| Per-install token | Generated on first run into `data/.wipit_token`. Required as `X-WIPIT-Token` header on every `/api/v1/*` route except `/health` and `/session`. A custom header forces a CORS preflight, which blocks the simple-request CSRF a malicious site could otherwise send. |
| SPA token delivery | `GET /api/v1/session` returns the token only when `Origin`/`Sec-Fetch-Site` indicates a same-origin or allow-listed request. `EventSource` cannot send headers, so SSE uses `?token=`. |
| Git hook | The generated `post-commit` script reads the token from the WIPIT data dir at run time (not embedded), so rotating the token doesn't need hook reinstalls. `wipit hook upgrade` / a UI banner re-installs hooks of the old format (detected by a version comment in the script). |
| Filesystem endpoints | `/repositories/fs` and `/browse-native` require the token. Listing is limited to directories (no files). |

---

## 6. Phased Implementation Roadmap

### Phase 0: Guardrails (before any feature work, ~2 days)
- [ ] **CI (GitHub Actions):** `pytest`, `ruff`, `mypy` (non-blocking at first), `tsc --noEmit`, `eslint`, `vite build`.
- [ ] **Pre-commit hooks:** ruff + prettier.
- [ ] **Benchmark baseline:** run `python wipit.py evaluate` and commit the result as `docs/benchmarks/baseline.json`. Every later reconciler change is compared to this.
- [ ] **Legacy DB fixture:** snapshot a DB produced by the current code for the migration tests (§3.2).

### Phase 1: Engine Foundation & Defect Remediation
**Goal:** Project-level settings, author aliases and commit routing work reliably; schema ready for multi-repo and teams; local API secured.

- [ ] **Alembic setup** (`backend/alembic`, batch mode) + baseline + bootstrap logic + backup (§3.2).
- [ ] **Migration `0002`:** `project_repositories`, `project_members`, `git_identities`, `activity_log`, Task decoupling, with backfills (§3.2.3).
- [ ] **ProjectSettingsResolver (D1):**
  - `app/services/settings_resolver.py` → `EffectiveSettings` (global `wipit.toml` < preset < explicit project override), including the source of each value for the Settings UI.
  - `SemanticReconciler.reconcile(...)` takes `EffectiveSettings` as an argument instead of reading global settings in `__init__`.
  - Honor `auto_transition_enabled`.
- [ ] **Commit → project routing (D3):**
  - `resolve_projects_for_commit(repo, branch)` uses `project_repositories` + `tracked_branches`.
  - Run reconciliation **once per matching project**, scoping candidates by `Task.project_id`.
  - Commits on untracked branches are recorded but not reconciled (`processing_status="SKIPPED_BRANCH"`).
  - Branch-awareness compares against the project's primary repo's default branch.
- [ ] **Git identity resolution (D2):**
  - `IdentityResolver.resolve(author_email, author_name) -> user_id | None` (case-insensitive, also matches GitHub `noreply` emails `123+user@users.noreply.github.com` → `USERNAME`).
  - Author affinity compares the resolved `user_id` with `task.assigned_to`.
  - `Commit` gains a nullable `author_user_id`, filled during processing.
- [ ] **Project members & repos APIs** (§3.3). Assignment endpoints only accept users who are project members (`422` otherwise).
- [ ] **Dynamic heuristic lexicon (D10):** build it from `ARCHETYPE_DOMAIN_KEYWORDS[archetype]` + top tokens of project task titles/criteria; cache per project, invalidate when tasks change. Remove the hardcoded `domain_tags` and `multi_domain_pairs`.
- [ ] **Local security baseline (D9):** everything in §5.
- [ ] **Move business logic out of routers:** settings merging (`api/projects.py`) and PRD commit (`api/prd.py`) move into `services/`. Routers only validate, call a service, and format the response.

**Verification Gate 1:**
- Migration test: legacy fixture DB → `upgrade head` → all rows preserved, every task has `project_id`, every legacy user is a member of every legacy project, identities backfilled.
- A project with `auto_transition_threshold=0.95` flags a commit that the global 0.85 would auto-apply; `auto_transition_enabled=false` never auto-applies.
- A commit authored under a secondary alias gets the affinity boost.
- Two projects sharing one repo with different `tracked_branches`: a commit only touches tasks of the project tracking that branch.
- Cross-origin `fetch` from a non-allow-listed origin and requests without a token are rejected; the hook still works.
- Benchmark is not worse than the Phase 0 baseline.

---

### Phase 2: Asynchronous Job Pipeline, Live SSE Contract & Frontend Foundation
**Goal:** No request ever blocks on git or the LLM; the board updates live and reliably; the frontend has the plumbing the onboarding wizard needs.

**Backend**
- [ ] **Job queue (D8):** `jobs` table + `app/services/job_worker.py` (§4 rules), started in the FastAPI lifespan.
  - `/hooks/commit`, `/repositories/{id}/scan`, the polling observer and `/prd/parse` enqueue jobs and return `202 {job_id}`.
- [ ] **Batched embeddings:** `OllamaClient.get_embeddings(texts: list[str])` using Ollama `/api/embed` (array input), with the per-text `/api/embeddings` as fallback.
  - Task creation saves immediately with `embedding=NULL` and enqueues `EMBED_TASKS`.
  - The reconciler embeds any candidate missing an embedding on demand, so nothing is skipped.
- [ ] **Typed event envelope (D5):** `app/schemas/events.py`. All publishers go through `activity.record(...)`, which writes to `ActivityLog` then publishes to the bus. Publish `reconciliation_created`, `job_progress` and `job_finished`.
- [ ] **SSE replay:** `/events/stream` reads `Last-Event-ID`, replays newer `activity_log` rows (filtered by `project_id` when given), then streams live. A heartbeat comment every 15s.

**Frontend (incremental, per Decision #5)**
- [ ] **Generated API types:** `openapi-typescript` generates `src/types/api.gen.ts` from `/openapi.json` (npm script `gen:api`, checked by CI). `types/index.ts` re-exports from it, and hand-written duplicates are deleted as views migrate.
- [ ] **TanStack Query:** introduce `QueryClientProvider`; migrate the tasks, reconciliations, pending reviews and jobs data first. SSE events map to `queryClient.setQueryData` (task patches) or `invalidateQueries` (everything else). This removes the full `loadProjectData()` reload on every event.
- [ ] **`useSSE` fix (D4):** callbacks in `useRef`, a single connection for the app's lifetime, last `event_id` kept and sent on reconnect.
- [ ] **React Router:** URLs `/projects`, `/projects/:projectId/:tab`, `/projects/new`, `/projects/new/:draftId`. Refreshing keeps your place; the back button works; tabs can be deep-linked. Replaces the `activeTab`/`selectedProject` state in `App.tsx`.
- [ ] **Background activity indicator:** a header pill driven by `job_progress` events ("Analyzing commit 8a4f21… 2 queued"), linking to a jobs panel that lists failures with Retry.

**Verification Gate 2:**
- `/hooks/commit` responds in < 100 ms; the commit is processed by the worker; killing the server mid-job and restarting completes it.
- An auto-applied transition moves the card on an open board without any refetch of the task list (checked in the network tab).
- Disconnecting the network for 30s and reconnecting replays the missed events.
- The EventSource opens exactly once per page load.
- Committing 20 PRD tasks returns immediately; embeddings complete in one batched job.

---

### Phase 3: All-In-One Project & Team Onboarding Experience
**Goal:** The PM sets up a project, connects the codebase, maps the team, ingests requirements and chooses an automation policy in one flow, with nothing left to configure later.

#### 3.1 Step 0: System readiness (first run, and whenever `/system/readiness` reports a problem)
- [ ] Checklist screen: Git found · Ollama reachable · `chat_model` / `embed_model` present (with a **Pull model** button that streams progress from Ollama `/api/pull`) · DB at latest revision.
- [ ] Projects can still be created while models are missing. The UI clearly states that AI features fall back to heuristics until the models are installed.

#### 3.2 Unified onboarding wizard (full-page route `/projects/new`, saved to `OnboardingDraft` after each step)
- [ ] **Step 1: Basics:** name, description, archetype. Optional and collapsed: project key prefix (e.g. `PAY`), target date.
- [ ] **Step 2: Codebase & Git verification:**
  - Local folder (native dialog + in-app browser) or GitHub URL, or "Add later".
  - On select, call `/repositories/validate` and show the result:
    - **branches** (pick tracked branches; default = default branch)
    - **detected stack** (from `package.json`, `pyproject.toml`, `requirements.txt`, `go.mod`, `pom.xml`, `Cargo.toml`, used to prefill roles)
    - **authors** (feeds Step 3)
  - `NOT_A_REPO` → explicit "Initialize a Git repository here?" confirmation (D7). `CLONE_FAILED` → show the reason (auth/network/not found) with Retry; no silent fallback.
  - **History baseline** choice: *Start tracking from now* (default) or *Import last N commits* (N ≤ 50, runs as an `IMPORT_HISTORY` job after launch so the board starts with real progress).
  - "Install Git hook" is on by default; it is verified at launch (§3.3).
- [ ] **Step 3: Team roster (progressive):**
  - Discovered authors are grouped into probable people (same name, or same local part across emails / GitHub noreply addresses) and shown as cards with commit count and last commit date.
  - Each card has a suggested role (from the paths they touched and the detected stack) and **Add** / **Merge with…** / **Ignore**. "Add all" is one click.
  - Also: add people manually (PM/QA/design who don't commit), paste CSV, or pick existing users from other projects.
  - Required fields: name, email, role. Everything else is enriched later (Phase 4).
- [ ] **Step 4: Scope & backlog ingestion:**
  - Upload a PRD (PDF, Markdown, text), paste spec text, AI archetype scaffold (intent prompt), or empty board.
  - Parsing runs as a `PARSE_PRD` job with live progress. The result opens in an **inline review grid** (reuse the Story Matrix components): edit or delete tasks, adjust priority, and change assignees (suggested from the Step 3 roster via `smart_assign_tasks_to_users`, limited to roster members).
  - Nothing is saved until Launch; the reviewed tasks live in the draft.
  - The AI scaffold no longer requires a repo, because `Task.repo_id` is nullable.
- [ ] **Step 5: Automation policy presets:**

  | Preset | `auto_transition_enabled` | Auto-move ≥ | Review queue ≥ | Author boost |
  |---|---|---|---|---|
  | *Manual* | false | n/a | 0.60 | 0.10 |
  | *Conservative* | true | 0.92 | 0.65 | 0.05 |
  | *Balanced (Recommended)* | true | 0.85 | 0.60 | 0.10 |
  | *Autonomous* | true | 0.78 | 0.55 | 0.15 |

  - An "Advanced" disclosure shows the raw numbers.
  - The review owner defaults to the PM member.
- [ ] **Step 6: Review & launch:** a summary of every step with "Edit" links → one `POST /projects/onboard` → redirect to the Story Matrix (when a backlog was ingested) or the board.
- [ ] Wizard forms use **react-hook-form + zod** (schemas generated from, or kept in line with, the OpenAPI types).
- [ ] `CreateProjectModal.tsx` (775 lines) is retired. The wizard is built as one component per step under `components/Onboarding/`.

#### 3.3 Transactional onboarding endpoint (D6, D7)
`POST /api/v1/projects/onboard` takes the full draft payload. Order of operations:

1. **Validate everything up front** (paths exist, URLs are well-formed, emails are unique, roster identities are not claimed by another user). Return `422` with per-step, per-field errors, which the wizard uses to jump to the failing step.
2. **Filesystem preparation outside the DB transaction:**
   - Clone into a temp dir `data/repos/.tmp-<uuid>`, then rename into place once it succeeds.
   - `git init` only if `init_if_missing=true`.
3. **Single DB transaction:** repository rows → project → `project_repositories` → users / `git_identities` (reusing existing users matched by identity) → `project_members` → typed settings → tasks (embeddings NULL) → activity log entry. Any exception rolls back everything.
4. **After commit:**
   - Install hooks and verify them: the endpoint sends a synthetic ping through the hook path, and `hook_verified_at` is set.
   - Enqueue `EMBED_TASKS` and, if chosen, `IMPORT_HISTORY`.
   - Hook failure does **not** roll back the project. It is returned as a warning and shown on the setup checklist with a "Fix" action.
5. **Compensation:** if step 3 fails, delete the temp clone or the directory this request created. Never delete a pre-existing user folder.
6. Delete the draft and return `{project, warnings[], job_ids[]}`.

#### 3.4 Post-launch experience
- [ ] **Setup health card** on Overview: hook verified · models present · team mapped (share of the last 50 commits whose author resolves to a member) · backlog has tasks. Every unmet item has a direct fix action; the card can be dismissed once all items pass.
- [ ] **Unknown author prompt:** when a commit's author doesn't resolve to any identity, an activity item and a review-queue badge offer "Map to existing member / Add as member / Ignore". This keeps the roster complete without asking the PM up front.
- [ ] **Empty states** for every view show the action that fixes them ("No repository connected → Connect repository").

**Verification Gate 3:**
- Playwright E2E: new project with local repo + PRD + 3 discovered authors + Balanced preset in one pass → board shows tasks, members are listed, hook verified.
- Forced failure in step 3 (e.g. duplicate email inserted concurrently) → zero new rows in any table, temp clone removed, wizard shows the error on the right step.
- Closing the tab at Step 4 and reopening resumes the draft with the parsed backlog intact.
- No view after launch asks for configuration that the wizard collected.

---

### Phase 4: Progressive Team Intelligence & Smart Assignment v2
**Goal:** The PM enriches team profiles over time, and local AI distributes tasks intelligently and explains why.

- [ ] **Profile enrichment (schema §3.1.9):** TeamView member drawer with seniority, skills + proficiency, capacity, allocation, timezone, past domains, notes, and a list of Git identities (add/remove/merge).
- [ ] **Git-inferred expertise:** an `INFER_EXPERTISE` job runs after history import and then weekly.
  - Uses `git log --numstat` for each identity; aggregates by file extension → language, top-level path → module, and recency-weighted churn.
  - Results are saved as `user_skills(source=INFERRED, confirmed=false)` plus a per-member module ownership map (`member_module_ownership(project_id, user_id, path_prefix, share)`).
  - The UI shows suggestions the PM can confirm or dismiss (*"Hassan authored 84% of changes under backend/app/api → suggest Backend / Python"*). Inferred values never overwrite manual ones.
- [ ] **Smart assignment v2:** replace the round-robin in `smart_assign_tasks_to_users` with a scored ranker. Each factor is computed separately and stored as an explanation:
  1. Role affinity (task `target_role` vs `project_role`)
  2. Skill match (task text tokens / detected module vs confirmed skills)
  3. Module ownership (share of past changes under the paths most similar to the task)
  4. Capacity headroom (open points vs `capacity_pts_per_week × allocation_pct`; members without capacity count as neutral)
  5. Priority vs seniority (CRITICAL/HIGH lean towards Senior/Lead)

  The weights live in `EffectiveSettings`. Every suggestion carries a receipt (*"Assigned to Hassan: 92%: owns 71% of app/api, Backend role, 6/10 pts free"*).
- [ ] **Workload & capacity radar:** `GET /projects/{id}/workload` plus an Overview widget showing load vs capacity per member, overload warnings (> 100%), and "Suggest rebalance", which re-runs the ranker on the overloaded member's not-yet-started tasks. Feeds the existing Risk Radar.

**Verification Gate 4:**
- PRD synthesis suggests assignees with visible receipts; with capacity set, no member is suggested past 100% while others have headroom.
- Running inference twice doesn't duplicate skills, and confirmed or manual skills are never overwritten.
- Updating a profile doesn't change existing task assignments.

---

### Phase 5: Reconciler Quality, Multi-Task Matching & Polish
**Goal:** Better commit-to-task accuracy, operational visibility, and removal of compatibility shims.

- [ ] **Multi-task matching:** Stage 2 judges the top K candidates (not only the best), and every candidate above `review_flag_threshold` produces its own reconciliation. The existing `uq_task_commit` constraint already allows this. Merge commits are judged against the union of their branch's commits.
- [ ] **Branch-aware lifecycle:** commits on feature branches → `IN_PROGRESS`/`IN_REVIEW`; a merge into a tracked default branch → `DONE` for the tasks reconciled on that branch (looked up via the commits' reconciliations).
- [ ] **Feedback calibration:** PM approve/reject and undo decisions are logged with their scores. A per-project calibration job suggests threshold adjustments ("Last 30 reviews: 95% of items ≥ 0.80 were approved → lower auto-move to 0.80?"). It only *suggests*; the PM accepts the change.
- [ ] **LLM provider interface + prompt versioning:** `LLMProvider` protocol (Ollama implementation stays the default and only shipped one). Prompts move to `app/core/prompts/` with a `PROMPT_VERSION`, recorded in `evidence_json`.
- [ ] **Diagnostics panel:** `/diagnostics` view with Ollama latency (p50/p95), queue depth, failed jobs, reconciliation outcomes per day, and approval rate.
- [ ] **Structured logging:** JSON logs with `job_id` / `commit_sha` / `project_id` context in `data/logs/` (rotating).
- [ ] **One-command runner:** `python wipit.py up` builds `frontend/dist` if it is stale, runs migrations and the readiness check, then serves everything at `http://localhost:8765`.
- [ ] **Remove compatibility shims:** drop `Project.repo_id`, `User.git_usernames`, and the global-only `/users` assignment paths; delete the legacy PRAGMA bootstrap after one release.
- [ ] **Housekeeping:** split the remaining oversized components (`OverviewView` 897 lines, `StoryMatrixView` 567, `CodeIntelligenceView` 628) as they are touched; move the root-level PDF and images to `docs/assets/`; fix the README (it says `plan.md` is at the repo root, but it is in `docs/`; ports; the new `up` command).
- [ ] **Stretch, project templates:** "Save as template" (archetype, preset, roles, columns) → offered in wizard Step 1.

**Verification Gate 5:**
- `python wipit.py evaluate` shows precision/recall ≥ the Phase 0 baseline, with a separate multi-task subset added to `evaluation/dataset.py`.
- Diagnostics numbers match the database counts.

---

## 7. Testing Strategy (applies to every phase)

| Level | Tooling | Must cover |
|---|---|---|
| Unit | pytest | Settings resolver precedence, identity resolver, lexicon builder, assignment ranker, preset mapping |
| Migration | pytest + legacy fixture DB | Upgrade from the pre-Alembic schema; backfill correctness; downgrade of the latest revision |
| API | pytest + TestClient | Onboard transaction rollback, token/origin enforcement, 202 + job lifecycle, SSE replay |
| Worker | pytest (in-process worker) | Crash recovery, retries, dedupe, FIFO ordering |
| Frontend unit | Vitest + Testing Library | Wizard step validation, SSE → cache mapping |
| E2E | Playwright (Ollama mocked by a small stub server) | Onboarding happy path + failure path; live board update after a commit |
| Quality | `wipit evaluate` | No regression against the baseline at each gate |

---

## 8. Explicitly Out of Scope / Deferred

- Multi-user login, auth and RBAC (Decision #1); Postgres (Decision #4).
- Epics, milestones, sprints, and the `task_dependencies` join table. Valuable next, but not needed for the onboarding goal. Today's JSON dependencies continue to work.
- Cloud LLM providers. The provider interface (Phase 5) makes them possible later, but the air-gap guarantee stays the default.
- Jira/Linear import (CSV import covers the onboarding case).

### Risks & Mitigations
| Risk | Mitigation |
|---|---|
| Migrating existing local DBs corrupts data | Automatic backup before upgrade; migration test against a legacy fixture; batch mode for SQLite |
| The token breaks existing installed hooks | Hook reads the token at run time; version comment in the script plus an upgrade banner/command |
| Single worker becomes a bottleneck during history import | `IMPORT_HISTORY` runs at lower priority (live commits jump the queue); N capped at 50 |
| Identity grouping merges two different people | Grouping is only a *suggestion* in the wizard; merges need PM confirmation and can be undone via `/users/{id}/identities` |
| Incremental frontend migration leaves two patterns side by side | Migrate per view; CI lint rule bans new `useState` server-data fetching in migrated views |

---

## 9. Implementation Phasing Schedule

```mermaid
gantt
    title WIPIT Improvement Roadmap (working-day estimates)
    dateFormat  YYYY-MM-DD
    section Phase 0: Guardrails
    CI, pre-commit, benchmark baseline, legacy fixture :p0, 2026-11-17, 2d
    section Phase 1: Engine Foundation
    Alembic baseline + bootstrap + backup             :p1_1, after p0, 3d
    Migration 0002 (repos, members, identities, log)  :p1_2, after p1_1, 3d
    Settings resolver + project routing (D1, D3)      :p1_3, after p1_2, 3d
    Identity resolver (D2) + members/repos APIs       :p1_4, after p1_3, 3d
    Security baseline (D9) + lexicon (D10) + service extraction :p1_5, after p1_4, 3d
    section Phase 2: Async Engine & Frontend Foundation
    Job queue + worker + batched embeddings (D8)      :p2_1, after p1_5, 4d
    Event envelope, ActivityLog, SSE replay (D4, D5)  :p2_2, after p2_1, 3d
    OpenAPI types, TanStack Query, Router, job pill   :p2_3, after p2_2, 5d
    section Phase 3: Unified Onboarding
    Readiness + validate + drafts APIs                :p3_1, after p2_3, 3d
    Onboard transaction + compensation (D6, D7)       :p3_2, after p3_1, 3d
    Wizard UI steps 1-6 + author grouping (D11)       :p3_3, after p3_2, 7d
    Setup health card, unknown-author prompt, empty states, E2E :p3_4, after p3_3, 3d
    section Phase 4: Team Intelligence
    Profile schema + member drawer                    :p4_1, after p3_4, 4d
    Git-inferred expertise job                        :p4_2, after p4_1, 3d
    Smart assignment v2 + workload radar              :p4_3, after p4_2, 5d
    section Phase 5: Quality & Polish
    Multi-task + branch lifecycle + calibration       :p5_1, after p4_3, 6d
    Provider interface, diagnostics, logging, wipit up :p5_2, after p5_1, 4d
    Shim removal, housekeeping, benchmark gate        :p5_3, after p5_2, 3d
```

---

## 10. Summary of Architectural Principles Retained

- **100% Local Air-Gap Guaranteed:** No code diffs, commit messages, or PRD text leave the local machine. All processing runs on local Ollama models (`qwen2.5:1.5b` and `bge-m3`). The local API is no longer reachable by other websites.
- **Zero Configuration Trap:** Smart defaults at every stage. A PM can launch a project in under 60 seconds with simple inputs, and nothing collected during onboarding is ever asked for again.
- **Explainability First:** Every automated card transition, task assignment and threshold suggestion generates inspectable reasoning receipts, so the PM always understands why the AI acted.
- **Never Lose the PM's Data:** Migrations back up first, onboarding is transactional, and every autonomous action is reversible and logged.
