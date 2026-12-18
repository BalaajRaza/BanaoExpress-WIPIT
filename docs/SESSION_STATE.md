# WIPIT session state

Handoff for the next working session. Last updated: 2026-11-18.

Read this together with [CLAUDE.md](../CLAUDE.md) (rules and commands) and [improve02.md](improve02.md) (the plan
the current work implements).

---

## 1. Where things stand

- **Branch:** `main`. The user commits their own work in logical chunks; the latest commit is
  `3c44efc fix(auth): connect session management…`.
- **Uncommitted:** about 33 files from the last round of manual-testing fixes (listed in section 4). All of them
  are tested: 233 backend tests pass, `npx tsc --noEmit` is clean, `npm run build` succeeds.
- **Phase:** the improve02 work packages (WP1–WP8) are implemented. The user is now **testing the app by hand**
  and reporting issues in batches. The fix loop: reproduce, find the root cause, fix, add a regression test,
  verify against a running server, report.
- **Next topic the user flagged:** "some issues with explainability". They haven't described them yet. Ask
  for specifics, or have them run the app and describe what they see.

---

## 2. What WIPIT is (one paragraph)

A local-first tool that turns a PRD into requirements, then into planned tasks with suggested owners. It
watches Git commits and matches them to tasks, explaining every AI decision. Small teams (5–10). The stack:
- **Backend:** FastAPI, sync SQLAlchemy, SQLite in WAL mode, Alembic migrations 0001–0011, and one asyncio job
  worker over a persistent `jobs` table.
- **Live updates:** server-sent events.
- **Frontend:** React 18, Vite, Tailwind, lucide-react.
- **AI:** local Ollama (qwen2.5:1.5b, bge-m3) by default, with optional Gemini through an OpenAI-compatible
  endpoint.

### Core flow (improve02)

1. **Documents.** Uploads go through ingestion guardrails: magic bytes, extraction, quality limits, injection
   scan, classification.
2. **Requirements (Pass A).** Each requirement carries a verbatim quote that is checked against the document
   (VERIFIED, VERIFIED_FUZZY or UNVERIFIED). Open questions are collected too.
3. **Backlog (Pass B).** Task proposals are validated and traced to requirements, with coverage gates. Owners
   are suggested by a deterministic, explainable ranker.
4. **Commit.** Proposals become board tasks with keys like `PA-1`.
5. **Commits.** Commits are matched per acceptance criterion with a composite confidence score. Trust levels
   (SHADOW, ASSISTED, AUTONOMOUS) decide what may change without approval.

Every AI output is an `AIDecision` record: signals, sources, alternatives, engine, model, prompt version, and
whether data left the machine.

---

## 3. User decisions and constraints (still in force)

- **AI provider:** Gemini only, with one API key. Rate limits apply per project, and local Ollama is the
  fallback. Key handling:
  - The key lives in `data/secrets.toml` (gitignored), already set, 53 characters.
  - Never read it, print it or ask for it.
  - Never store it in SQLite or `wipit.toml`, log it, or return it from an API.
- **Cloud is opt-in per project.** `cloud_documents_allowed` and `cloud_commits_allowed` default to false.
  When false, Gemini is skipped silently ("project has not consented to cloud use"). This is the usual reason
  for "No AI model could read this document". The Requirements page now shows an "Allow gemini for documents"
  button.
- **Trust:** SHADOW is the default for new projects. Suggestions never move cards, and fallback (HEURISTIC)
  results are never applied automatically.
- **No outbound notifications** (email, Slack and the like) for now.
- **Team size:** 5–10 people.
- **Commits:** only when the user asks. The user usually commits themselves.
- **Login:** the sign-in page must always come first when the app starts (see section 5).
- **Project deletion:** the user must type `KICKit-<ProjectName>` to confirm.

---

## 4. Uncommitted work (last session)

Each item below was reported by the user during manual testing and is now fixed and tested.

### Requirements and document understanding

- **Rule-based fallback reads PRD structure.** `backend/app/core/understanding/fallback.py`. When no model
  answers, the fallback reads labelled fields (`**Description:**`, `**Priority:**`, `**Target Role:**`),
  Acceptance Criteria bullets, and non-functional labels (Performance, Security…). It still picks up
  must/should sentences. On `Desktop/test/PRD.md` it gives 12 verified requirements and 9 tasks with real
  titles, priorities, roles and criteria. `tasks_from_requirements(reqs, sections)` now takes section text.
- **Quote check is format-tolerant.** `backend/app/core/understanding/quotes.py`. Matching ignores case,
  whitespace and Markdown (bullets, `**`, backticks) and also searches the section heading.
  `understanding_service._source()` passes heading plus text. Invented quotes still fail.
- **Clear fallback explanations.**
  - Pass A returns `engine` = `LLM`, `MIXED` or `HEURISTIC`, plus `fallback_reasons` in plain words
    (`_plain_reasons()`).
  - The Requirements page explains rule-based reading and lists the reasons.
  - `GET /understanding/status` now includes an `ai` block: `cloud_provider`, `local_provider`,
    `cloud_documents_allowed`.
  - New `frontend/src/components/Requirements/AIReadingNotice.tsx` shows which model reads documents, with a
    one-click "Allow gemini for documents" button.
- **Classification prompt v1.2.0.** `core/ingestion/classify.py`. qwen was copying the template
  `"REQUIREMENTS|PARTIAL|NOT_A_SPEC"` into its answer; the prompt is now example-based.
- **Source panel renders Markdown.** New `frontend/src/components/Requirements/SourceText.tsx` renders bullets
  and bold labels instead of raw `*`/`**`, and still highlights the quote. The Why panel shows quotes through
  `stripMarkdown()` from `utils/plainText.ts`.

### Onboarding

- **Step 4 has three modes:** `LATER` (new default, "Skip for now (recommended)"), `DOCUMENTS` and
  `DESCRIBE`. Reading documents takes minutes and belongs on the dashboard.
- **Landing after launch:** a project with tasks opens on the board; otherwise it opens on the Requirements
  tab (`activeTab 'prd'`). See `App.handleProjectCreated`.
- **Header "Ingest PRD"** no longer needs a linked repository.

### Backlog without a team (no re-planning needed)

- **Plan and owners are separate.** Planning doesn't depend on the team; only owners do.
  - New `understanding_service.resuggest_owners()`.
  - New endpoint `POST /backlog/proposals/suggest-owners` re-suggests owners only. It keeps owners a person
    chose: assignment decision ACCEPTED or EDITED, or set by hand.
  - New endpoint `GET /backlog/members` returns the exact list suggestions use, and the owner dropdown now
    uses it. Before this, the dropdown showed every workspace user while suggestions only used project
    members.
- **New `frontend/src/components/Requirements/TeamGapPanel.tsx`.** It appears when the team is empty.
  - In a project: add existing workspace users with one click, or add someone new by name, email and role.
  - In onboarding: a "Team step" button.
  - After people are added, owners are suggested automatically once.
- **Re-plan asks first.** Re-plan deletes planned tasks and the user's edits, so it now offers three choices:
  "Keep my plan", "Only suggest owners" and "Re-plan anyway".

### Team members

- **Root cause of "cannot add team members":** the onboarding roster allowed QA and DESIGN, but the user
  schemas only allowed 5 roles. `GET /users` returned 500, the frontend swallowed it (`getUsers().catch(() => [])`),
  and the Team page came up empty.
- **One shared role list.** New `backend/app/core/roles.py` defines `ROLES`, `ROLE_PATTERN` and
  `normalize_role()`.
  - Used by the user and auth schemas, onboarding, project add-member, and `to_user_response`. The response
    builder normalises stored free-text roles so one record can't break the listing.
  - The frontend `UserRole` type and the role pickers now include QA and DESIGN.
- **Team page and batch add join the project.** Both now also add the person to the open project
  (`projectId` prop), so they can be suggested as owners.

### Local model pipeline (Ollama) and UI work, after the round above

- **Default local model is now `phi4-mini:latest`** (was qwen2.5:1.5b). Measured on the user's 8 GB, CPU-only
  laptop (i5-1334U, no GPU) with `backend/scripts/bench_local.py` on `Desktop/test/PRD.md`: 3 batches, about
  6.8 minutes, 18 requirements, 18/18 quotes verbatim. About 5 tokens/s writing; reading the prompt is
  compute-bound and likes more threads (`num_thread = 8` in `wipit.toml`).
- **`core/llm_client.py`:** `generate()` now streams. `request_timeout_seconds` means "no output for N s",
  `max_total_seconds` (900) caps a call, and a stream that ends without Ollama's closing message is an error.
  It sets `num_ctx` (4096, Ollama's default silently truncates), `keep_alive` (5m chat, 30s embeddings), and
  `think: false` for hybrid Qwen3 models. It passes the output JSON schema (falls back to plain JSON if rejected).
  `last_stats` holds Ollama's load/read/write timings. The router's cloud-style `timeout_s` is deliberately not
  applied to local calls.
- **RAM guard (`check_memory`):** refuses to run when free RAM is below the context cache plus
  `min_free_ram_gb` (about 1.1 GB). It does NOT require room for the whole model: weights are memory-mapped and
  phi4-mini ran with 1.8 GB free. An earlier stricter version refused a model that runs. Needs `psutil`.
- **`ProposedTask` list fields** answered as one string are split into lists (the old qwen decompose issue).
- **Not verified yet:** Pass B (task breakdown) with phi4-mini, and a full run through the app on a database
  copy. Requirements are still stored only after all batches finish, so an interrupted run loses its work.
- **UI:** new `Common/ui.tsx` (Chip, Stat, MeterBar, Avatar), `Planning/SchedulePanel.tsx` (verdict banner,
  deadline bar, per-phase table, `cause` tag from the scheduler), and task rows with role/priority/dependency/
  criteria chips, role-mismatch warning and a density toggle in `TasksStage.tsx`. `Planning/roleFit.ts` mirrors
  the scheduler's role rule: keep the two in sync. Other screens (Why panel, Requirements notices) are next.
- **Product decisions discussed:** keep the In Progress column but treat it as a human-owned state that WIPIT
  proposes with evidence (not built yet); local mode on 8 GB is slow and runs as a background job.

### Earlier in the same round (already committed by the user)

- Login and account work (avatar menu, per-run login, profile and password endpoints): commits `ff0ea8f`…`3c44efc`.
- Already in `00f040b`, from the earlier rounds of this session:
  - Ctrl+C shutdown
  - project delete with typed confirmation
  - LaTeX/plain-text cleanup
  - job re-attach and status
  - board filtered by project
  - team-member double delete
  - classification combine rule

---

## 5. Behaviours that are easy to break

- **Login first.**
  - The session token is kept in `sessionStorage` (`frontend/src/services/session.ts`), so it survives a
    refresh but ends when the tab closes.
  - The JWT signing key is random for each server process (`core/security.py`, unless `WIPIT_JWT_SECRET` is
    set), so restarting logs everyone out.
  - In `--reload` dev mode every code reload logs you out.
  - Only `/auth/me` and the other `/auth/*` endpoints check the bearer token. The rest of the API is
    protected by the install token (`X-WIPIT-Token`). Login is a front door, not per-user access control
    (known gap, not requested yet).
- **Ctrl+C shutdown.**
  - `main.py` wraps uvicorn's signal handlers during startup (`_close_streams_on_exit`), so SSE streams end at
    once.
  - `cli._serve` uses `timeout_graceful_shutdown=3`, then `os._exit` if a worker thread is still inside a
    model call. The job is re-queued on the next start.
  - Don't move the handler wrapping to import time: uvicorn installs its handlers before it imports the app.
- **Quotes are never cleaned.** `plain_text()` (LaTeX, Markdown) applies to statements, titles, criteria and
  questions, never to `quote`.
- **Project deletion** goes through `services/project_deletion.py`, with explicit child deletes. Don't rely on
  SQLite FK cascades: the test DB has them off.
- **Board tasks** are fetched by `project_id`. Planned tasks have no repo until a commit matches them.

---

## 6. Known issues and ideas (not started)

- **Explainability issues:** the user mentioned some, not yet described. This is the next topic.
- **Local models on 8 GB:** phi4-mini works but takes minutes per document (see section 4). Qwen3 and Gemma
  3 4B have not been tried; reasoning-mode models are too slow on this CPU.
- **Gemini once returned HTTP 503** (seen in logs). Retry/backoff is limited to one attempt.
- **Duplicate users** exist in the user's DB: three "Hassan" rows with different emails. A merge UI might be
  wanted.
- **Silent `.catch(() => [])`** in `App.loadInitialData` can hide server errors, as in the roles bug.
- **Code-quality backlog:**
  - `datetime.utcnow()` deprecation warnings (13)
  - a large frontend bundle (>500 kB)
  - TanStack Query and React Router are installed but barely used

---

## 7. How to run and verify

```bash
python wipit.py server                    # backend on :8765 (restart it after backend changes; it does not reload)
cd frontend && npm run dev                # frontend on :3000
python -m pytest backend/tests -q         # 233 tests at handoff
cd frontend && npx tsc --noEmit && npm run build
python backend/scripts/check_gemini.py    # tiny content-free Gemini request; ask the user first (uses their key)
```

**Live checks without touching the user's database.** Run a test server with a scratch config:
- Set `WIPIT_CONFIG` to a toml with `[general] database_path` and `[security] token_path` in a temp folder.
- Copy the real `data/wipit.db` with `sqlite3`'s backup API from a read-only connection.
- Send `X-WIPIT-Token` from the scratch token file.
- Stop the server with `CTRL_BREAK_EVENT` (Windows).

Don't start the server from `backend/`: with the default config it creates a stray `backend/data/wipit.db`.
One such file was created earlier and may still exist. It's empty and safe for the user to delete.

The user's test PRD is `C:\Users\Hassan\Desktop\test\PRD.md` (outside the repo). It's a structured "TaskFlow"
PRD with 9 tasks and a non-functional section.
