# WIPIT: architecture review and improvement plan

I only read files and ran the backend tests (57 pass). Nothing was created or changed. Below I cover what the system is, then the defects I confirmed, then the improvement plan in order.

---

## Part 1: How the system works today

### 1.1 Architecture

WIPIT is a local-first, single-machine tool built from three pieces:

| Layer | Tech | What it does |
|---|---|---|
| **Engine** | FastAPI + SQLAlchemy (sync) + SQLite (WAL) | REST API, an in-memory server-sent events (SSE) bus, and an optional background job that polls repos for commits |
| **AI** | Ollama (`qwen2.5:1.5b` chat, `bge-m3` embeddings) | Works out what a commit was for, embeds tasks, acts as the "judge", parses PRDs, and drafts a starting backlog |
| **UI** | React 18 + Vite + Tailwind (no router, no state library) | A single-page app that talks to the engine over `/api/v1` and listens to SSE |

Commits reach the engine in two ways:
- a `post-commit` Git hook that `curl`s `/hooks/commit`
- or the polling job in [git_observer.py](backend/app/services/git_observer.py)

### 1.2 Directory structure

```
wipit.py                 → CLI shim (adds backend/ to sys.path → app.cli.main)
wipit.toml               → global config (Ollama, thresholds, observer, sanitizer)
backend/app/
  main.py                → FastAPI app, lifespan (init_db, start observer), SPA fallback
  config.py              → Pydantic settings + TOML discovery (cwd → parents)
  database.py            → engine, session, create_all + hand-rolled ALTER TABLE "migrations"
  cli.py                 → Typer: health, server, repo/user/task add, demo, analyze, evaluate, stress
  api/                   → 9 routers: projects, repositories, users, tasks, commits,
                           reconciliations, hooks, events (SSE), prd
  core/                  → domain/AI logic (no DB): git_ops, diff_sanitizer, intent_extractor,
                           embeddings, reconciler, llm_client, prd_parser, archetypes,
                           intelligence (pulse/risk), dialog (native folder picker)
  services/              → stateful orchestration: reconciliation_service, task_service,
                           git_observer, event_bus, hook_service
  models/ schemas/       → 6 ORM tables / Pydantic DTOs
  evaluation/            → benchmark dataset, harness, stress tests
frontend/src/
  App.tsx (608 lines)    → all app state, tab routing, SSE wiring, modals
  components/            → Board, PRD, Project, Team, TaskDetail, HITL, Views (9), Layout, Navigation
  services/api.ts        → fetch wrapper
  hooks/useSSE.ts        → EventSource with reconnect
  types/index.ts         → hand-maintained copies of the backend schemas
```

### 1.3 Entry points

- **Backend:** `python wipit.py server` → [cli.py](backend/app/cli.py) → uvicorn → [main.py](backend/app/main.py). The lifespan step runs `init_db()` (create tables, patch columns, backfill a default project) and starts the polling job when `mode` is `poll` or `watch`.
- **Frontend:** [main.tsx](frontend/src/main.tsx) → [App.tsx](frontend/src/App.tsx). The app opens on the Projects page; picking a project shows the sidebar tabs (`init/prd`, `matrix`, `board`, `code`, `reviews`, `activity`, `overview`, `commits`, `repos`, `team`).

### 1.4 Data model

```
Project ──(0..1)── Repository ──< Commit ──< Reconciliation >── Task
   └───────────────────────────< Task (project_id nullable, repo_id REQUIRED)
User (global; role enum; git_usernames JSON) ── assigned to Task / reviews Reconciliation
```

### 1.5 Core workflow: commit to board

[reconciliation_service.py](backend/app/services/reconciliation_service.py), `process_commit`, runs these steps under one global lock:
1. Find the repo, or register it automatically.
2. Skip the commit if it was already processed.
3. Read the commit's metadata, files and diff with git.
4. Clean the diff ([diff_sanitizer.py](backend/app/core/diff_sanitizer.py)): drop noise files, redact secrets, trim to the token budget. Commits with no code changes skip the LLM entirely.
5. The LLM extracts the commit's intent, with a heuristic fallback ([intent_extractor.py](backend/app/core/intent_extractor.py)).
6. **Stage 1:** compare the intent's embedding with the embeddings of every active task in *this repo*, add a boost when the author matches, and keep the top K.
7. **Stage 2:** the LLM judge checks the single best candidate. Confidence is blended (70/30 or 80/20).
8. Route by threshold:
   - ≥0.85 → `AUTO_APPLY`. If the task is done but the commit is not on the default branch, the task moves to `IN_REVIEW` instead.
   - ≥0.60 → `FLAG_FOR_REVIEW`. The task moves to `IN_REVIEW` and waits for a PM to approve.
   - Otherwise → `IGNORE`.
9. Save the Commit and Reconciliation rows (with evidence JSON) and publish SSE events.
10. Undo: [reconciliations.py](backend/app/api/reconciliations.py) can reverse a reconciliation and records the reversal as a "HUMAN_OVERRIDE".

### 1.6 Onboarding workflow today

[CreateProjectModal.tsx](frontend/src/components/Project/CreateProjectModal.tsx) has three steps:
1. Name, description and archetype
2. Repo: local, GitHub, existing or skip
3. Backlog: AI scaffold or empty

The browser then makes up to five separate calls in a row: `createRepository` → `installHook` → `createProject` → `scaffoldProject` → `commitPRDTasks`. PRD upload, team setup and automation settings each live on separate screens you have to find afterwards.

---

## Part 2: Defects I confirmed

These come first because several make existing features useless or misleading.

| # | Severity | Finding | Evidence |
|---|---|---|---|
| D1 | **High** | **Project settings are never applied.** Per-project thresholds, `auto_transition_enabled`, `tracked_branches` and `observer_mode` are saved and editable in the UI, but the reconciler only reads the global `wipit.toml`. The Settings modal changes nothing. | `grep settings_json` finds no readers outside [projects.py](backend/app/api/projects.py); [reconciler.py](backend/app/core/reconciler.py) uses `get_settings().reconciliation` |
| D2 | **High** | **Git identity aliases are never used.** `User.git_usernames` is stored, but author matching uses only `assignee.email`. A dev who commits as `david@personal.com` gets no affinity boost. | [reconciliation_service.py](backend/app/services/reconciliation_service.py), where candidates are built |
| D3 | **High** | **Candidate tasks are filtered by repo, not by project.** Two projects on the same repo share one pool of candidates. Branch awareness uses `repo.default_branch` and ignores the project's tracked branches. | `Task.repo_id == repo.id` filter |
| D4 | **Med-High** | **The SSE connection reconnects on every render.** `useSSE` depends on `[callbacks]`, and `App.tsx` passes a new object literal each render. The EventSource closes and reopens constantly, and events in the gaps are lost. | [useSSE.ts:101](frontend/src/hooks/useSSE.ts#L101) |
| D5 | **Med** | **Event payloads have no shared contract.** `task_updated` sends `{id, status}` from `tasks.py` but `{task_id, new_status}` from the reconciler. The UI merges on `id`, so autonomous moves (the main feature) only show up because of a later full reload. `reconciliation_created` is listened for but never published. | grep results above |
| D6 | **Med** | **Onboarding is not atomic and hides failures.** If project creation fails, the repo it created is left behind. Hook and scaffold failures only go to `console.warn`. The AI scaffold is skipped silently when no repo is connected. | [CreateProjectModal.tsx:176-275](frontend/src/components/Project/CreateProjectModal.tsx#L176-L275) |
| D7 | **Med** | **Repo registration fails silently in two ways.** A failed GitHub clone quietly becomes an empty `git init` repo with a remote set, and a folder that isn't a repo gets `git init` run on it without asking. The user thinks it's connected when it isn't. | [repositories.py:108-140](backend/app/api/repositories.py#L108-L140) |
| D8 | **Med** | **Heavy work runs inside HTTP requests.** `/hooks/commit` and `/repositories/{id}/scan` run the whole LLM pipeline synchronously behind a global lock with a 120s timeout. PRD commit makes one embedding call per task, one after another. | hooks.py, prd.py |
| D9 | **Med (security)** | **Any website can call the local API.** There is no auth and CORS is `*`, so any page open in the user's browser can call `localhost:8765`. That includes listing the filesystem (`/repositories/fs`), running `git init` on any path, and reading every task and commit. That cuts against the "nothing leaves your machine" promise. | [main.py](backend/app/main.py) CORS, [repositories.py](backend/app/api/repositories.py) `/fs` |
| D10 | **Low-Med** | **The fallback heuristic judge is tuned to the benchmark.** It hard-codes a vocabulary (`auth`, `stripe`, `redis`, `kanban`…) and specific domain pairs, so it won't generalize to real projects. | [reconciler.py](backend/app/core/reconciler.py) `heuristic_judge` |
| D11 | **Low** | **The wizard throws away data it already has.** It finds a repo's contributors (`list_repo_authors`) and shows only "N authors discovered". The user then re-enters those same people by hand. | [CreateProjectModal.tsx:530](frontend/src/components/Project/CreateProjectModal.tsx#L530) |

---

## Part 3: Improvement plan

Five workstreams, ordered so each builds on the previous one. I've marked where this extends your own [refinement_plan.md](docs/refinement_plan.md). Its Stage 3, "Repository & Team Affinity Mapping", was never built.

### Workstream A: Fix the foundation (do this first)

1. **Settings resolution service.** Add one `ProjectSettingsResolver` that reads the global config, then applies project overrides, and returns a typed `EffectiveSettings`. Pass it into the reconciler on every commit. Fixes D1 and D3.
2. **Commit → project routing.** Resolve commit → repo → project(s), filter candidates by project, and respect `tracked_branches`. Ignore commits on branches that aren't tracked.
3. **Identity resolution.** Add a `GitIdentity` table (email/name → user) and use it for author affinity and attribution. Fixes D2.
4. **Background job pipeline.** Hooks and scans should only *enqueue* work, in a persistent `jobs` table processed by an asyncio worker, with retries. The UI then shows status ("Analyzing a1b2c3…"). Batch the embedding calls. Fixes D8.
5. **Typed event contract.** Define one schema, `{type, project_id, entity, id, data}`, use it on both sides, and give `useSSE` stable callbacks via `useRef`. Support `Last-Event-ID` so missed events can be replayed from an activity log. Fixes D4 and D5.
6. **Local security hardening.** Restrict CORS to the UI origin, add a per-install token (generated on first run and written into the hook script), and check the `Origin` header. Fixes D9.
7. **Honest repo registration.** Never `git init` without explicit consent. Report clone failures clearly, with an "authenticate / retry" path. Fixes D7.

### Workstream B: Data model rework (prerequisite for proper onboarding)

| Change | Why |
|---|---|
| **Alembic migrations** replace the PRAGMA patching in `database.py` | Safe schema changes from here on |
| **`ProjectRepository`** (many-to-many) | Real projects have separate frontend, backend and infra repos |
| **`Task.repo_id` becomes nullable**; tasks belong to projects, and the repo is inferred from commits | Today you can't create a task before connecting a repo |
| **`ProjectMember`** (user, project_role, allocation %, capacity pts/week, joined_at) | Team becomes per project, not global |
| **Richer `User`/`MemberProfile`**: title, seniority, years of experience, timezone, working hours, skills (`Skill` + `UserSkill` with proficiency), prior experience/domains, notes | Required for team onboarding and smart assignment |
| **`Epic` / `Milestone` / `Sprint`** + `TaskDependency` table (replacing the JSON `blocked_by`/`blocks`) | Structure that PRDs and scaffolds can fill in; dependency data you can query |
| **`ActivityLog`** (generic, append-only) | One audit trail for the activity feed, SSE replay and analytics |
| **`OnboardingDraft`** (project-scoped JSON + current step) | A setup you can leave and resume, server-side |
| **Typed `ProjectSettings` schema** replacing the free-form `settings_json` | Validation, defaults, migrations |

### Workstream C: Project onboarding redesign (your main ask)

The aim is to collect everything once, up front, with good defaults. Every step can be skipped, but anything skipped shows up later on a setup checklist, never as a surprise.

**Step 0: System readiness, first run only.** Check Git, Ollama and the required models inside the UI, show model-pull progress, and test the hook endpoint. Today this only exists as `wipit.py health`.

**The wizard:** a full-page flow, not a modal, with its draft saved after every step.

1. **Basics.** Name, project key (e.g. `PAY` → `PAY-12` task IDs), description, archetype, goals and success criteria, start and target dates, methodology (Kanban or Scrum plus sprint length), and workflow columns (start from a template).
2. **Codebase.** Connect one or more repos (local, GitHub or existing). Then auto-detect:
   - the default branch
   - the tech stack (`package.json`, `pyproject.toml`…)
   - which top-level folders belong to which module

   Choose tracked branches. Install the hook and **verify it with a live test call**. Optionally import history (last N commits or since a date) so the board starts with real progress instead of empty.
3. **Team.** Covered in Workstream D below. Prefill it with the contributors found in step 2.
4. **Scope and backlog.** Pick one, all with an inline review grid (reuse the StoryMatrix) before anything is saved:
   - upload a PRD
   - paste text
   - AI scaffold from the archetype and description
   - import from CSV or Jira

   The PRD should produce epics, tasks, acceptance criteria, dependencies and suggested assignees in one pass.
5. **Automation policy.** Offer presets (*Conservative* / *Balanced* / *Autonomous*) instead of raw thresholds, with an "advanced" option that reveals the numbers. Also set who reviews flagged items and the notification preferences.
6. **Review & launch.** Show a summary of everything collected. One `POST /projects/onboard` call creates it all **in a single transaction**. That replaces the five calls the browser makes today (fixes D6). You land on the board with a dismissible "setup health" card.

**Supporting pieces:**
- Save project templates ("Save as template" → reuse the archetype, columns, team and policy).
- Give each view an empty state that offers the fix ("No repo connected → Connect").
- Add a project setup-checklist widget on the Overview, Atlassian-style.

### Workstream D: Team onboarding and management

1. **Import from Git first.** The wizard lists the discovered contributors and groups duplicate identities (same person, different emails). You confirm, merge and add the missing details. This reuses `list_repo_authors`, which the code already has.
2. **Member profile:** role, seniority, years of experience, skills with proficiency (from a skills list), past domains and projects, timezone, availability and capacity, and allocation % per project.
3. **Inferred expertise.** Analyze git history for each person: which languages, folders and modules they touch most (file ownership). Show it as "Suggested skills: React (high), Alembic (medium)" for the user to confirm. This fits WIPIT's local-AI angle well.
4. **Non-committer members.** PMs, designers and QA belong to the project but have no Git identity.
5. **Smart assignment v2.** Replace the round-robin by role in `smart_assign_tasks_to_users` with a score: skill match, module ownership, current open work vs capacity, and seniority vs task priority/complexity. Show *why* each person was suggested, consistent with your existing evidence ("receipts") approach.
6. **Workload view.** Per-member load vs capacity, overload warnings, and suggested rebalancing (this feeds your Risk Radar).
7. **Bulk import:** CSV with column mapping, plus vCard/LDAP later if needed.

### Workstream E: Code architecture and engineering quality

**Frontend**
- Add **React Router** so URLs reflect the project and tab (deep links, working back button, refresh keeps your place).
- Add **TanStack Query** for server data. It replaces the 20+ `useState` hooks and manual `loadProjectData()` reloads in `App.tsx`, and SSE events become cache invalidations. Add a small **Zustand** store for UI state.
- **Generate TS types from FastAPI's OpenAPI schema** (`openapi-typescript`) so `types/index.ts` can't drift from the backend.
- Split the oversized components: OverviewView (897 lines), CreateProjectModal (775), StoryMatrix (567). Introduce shared UI primitives, and **react-hook-form + zod** for the wizard.
- Add tests: Vitest for logic, Playwright for the onboarding flow and the commit → board update.

**Backend**
- Move business logic out of the route handlers (settings merging and PRD commit sit in the API files) and into services. Keep `core/` free of database code, as it mostly is now.
- Abstract the LLM provider behind an interface, keeping Ollama as the default. Version the prompts and log the prompt version in reconciliation evidence.
- Rework the reconciler:
  - let one commit match **several tasks**
  - use branch and PR-merge signals
  - learn per-project thresholds from approve/reject history
  - generate the heuristic judge's vocabulary from the project's tasks and archetype keywords instead of hard-coding it (D10)
- Add structured logging and a `/api/v1/diagnostics` page showing the job queue, LLM latency and error counts.

**Delivery**
- CI with GitHub Actions: pytest, ruff, mypy, `tsc`, eslint, and a frontend build.
- Add pre-commit hooks.
- A single `wipit up` command that builds and serves the UI from the engine (`main.py` can already serve `dist/`).
- Move the PDF and images out of the repo root, and fix the README, which says `plan.md` is at the root when it's in `docs/`.

---

## Part 4: Suggested phasing

| Phase | Scope | Outcome |
|---|---|---|
| **1. Stabilize** (~1–2 wks) | A1–A7, CI, OpenAPI types | Settings actually work, live updates are reliable, local API secured |
| **2. Re-model** (~1–2 wks) | Workstream B + Alembic + Router/TanStack Query migration | Schema ready for teams and multi-repo; frontend can grow |
| **3. Onboarding** (~2 wks) | Workstream C (wizard, transactional onboard API, drafts, checklist) | One-pass setup, nothing to configure later |
| **4. Team intelligence** (~2 wks) | Workstream D (git import, profiles, inferred expertise, assignment v2, workload) | The team onboarding you described, plus better auto-assignment |
| **5. Reconciler quality** (ongoing) | Multi-task matching, calibration, prompt versioning; rerun the benchmark after each change | Measurable accuracy gains on your evaluation suite |

## Part 5: Decisions you need to make

Phases 2–4 depend on these:
1. **Single operator or multi-user?** Today it's one PM's machine with team members as plain records. If teammates should log in, you need auth, roles and probably Postgres, and that changes Workstream B a lot.
2. **One project per repo, or many-to-many?** I recommend many-to-many.
3. **How much of the team profile is required versus optional?** I'd require only name, email/identity and role at onboarding, and let the rest be inferred or added gradually.

If you want to share this with others, I can turn it into a page or document. Otherwise, give me your answers to the three questions and I'll break Phase 1 into concrete tickets.