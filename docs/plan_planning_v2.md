# Planning v2: understand → timeline → phases → features → tasks → schedule

Status: implemented 2026-11-18 (Gemini for model steps; working days asked in the Timeline step; estimates in days).

## 1. Why the current results are poor

I traced the Presence run (`data/wipit.db`, draft `f792d621…`) end to end. These are the causes, from most to least important.

| # | Cause | Evidence | Effect |
|---|-------|----------|--------|
| 1 | **The work ran on `qwen2.5:1.5b`**, not Gemini. `wipit.toml` routes `req_extract`/`decompose` to Gemini first, but there is no `WIPIT_GEMINI_API_KEY` (no env var, no `data/secrets.toml`), so every call fell back to the local 1.5B model. | `ai_decisions.model = 'qwen2.5:1.5b'` on every decision | A 1.5B model can't read an 8-page PRD and plan a product. This alone explains most of the low quality. |
| 2 | **The extractor only looks for "must/shall" sentences** with a verbatim quote. Sections 1–5 and 8 describe features in prose ("Persistent Memory: retains history…", the roadmap table) and contain few "must"s. | 8 requirements, all from §6–§7 | Every real feature (memory, Buddy/Guide modes, crisis protocol, voice input, history) is missed. Only the NFRs survive. |
| 3 | **The PDF text is damaged before the model sees it.** pypdf drops spaces after bold text (`within800msto`), turns bullets into `�`, splits words at line hyphens (`execu-` / `tion`), and the table of contents becomes 4 junk sections (`1.2 The Product . . . . 3`). | `document_sections` rows 1–4; R-1 ends at "execu-." | Quotes and statements are cut mid-sentence (R-1, R-2, R-4). |
| 4 | **Decomposition is one prompt per "module"**, and for the tiny model that means roughly one task per requirement. | 6 proposals for 6 requirements | No real breakdown. |
| 5 | **Failures are silent.** `validate_tasks` drops duplicate titles with `continue`, and an empty or unusable model answer for a module produces zero proposals with no message. R-1 and R-2 were sentence fragments ("– Payload In:{…"), so the model produced nothing usable. | Coverage "No task yet for R-1, R-2" on every retry | The user can't tell why retrying never helps. |
| 6 | **There is no notion of time.** There are no dates on projects, phases or tasks, and estimates are only S/M/L. | `models/task.py`, `models/project.py` | Nothing can be scheduled or filtered by "today". |

Causes 1, 3 and 5 are fixable on their own. Causes 2, 4 and 6 need the new flow below.

## 2. The new flow, as a PM would do it

```
Documents ─► 1 Understand ─► 2 Timeline ─► 3 Phases & features ─► 4 Tasks ─► 5 Schedule ─► Launch
            (brief, PM edits)  (prefilled   (PM drags features    (per feature, (deterministic,
                                from doc)    between phases)       plain-language) PM adjusts)
```

Each step ends with a checkpoint the PM can edit, like today's requirements and backlog stages.

### Step 1: Understand the system (new)

The model reads the whole document and writes a **project brief** before anything is planned.

- Map-reduce for long documents: summarise each section (purpose, capabilities, constraints, dates mentioned), then merge the summaries into one brief.
- The brief contains:
  - one-paragraph summary
  - who it's for
  - platforms (e.g. iOS/Android via Flutter)
  - main parts of the system, in plain words
  - key capabilities
  - hard constraints (privacy, latency)
  - explicitly out of scope
  - **timeline facts found** (dates, durations, roadmap phases), each with its source quote
- UI: "Here's what WIPit understood". The PM can edit any field, and the edits feed every later step.

Presence result: "A mobile AI companion that remembers past conversations, adapts its tone to the user's mood, and responds safely in a crisis. Timeline found: 8 weeks in 4 two-week phases (§8)."

### Step 2: Timeline (new)

- Prefilled from the brief's timeline facts: start date (default today), deadline or duration, and phase lengths if the document has a roadmap.
- If nothing is found, the PM must enter a deadline or duration. This is the only required question.
- Working calendar: working days (Mon–Fri by default) and hours per person per day (default 6). Optional holidays.
- Team capacity comes from the roster (step 3 of onboarding). Each member gets an availability %, which `ProjectMember.allocation_pct` already stores.

### Step 3: Phases and features (replaces "Requirements")

**Phases**
- If the document has a roadmap, its phases become the skeleton (Presence: 4 × 2 weeks).
- If it doesn't, the model proposes 3–6 phases in a sensible order (foundations → core experience → secondary features → hardening and launch), and the deterministic scheduler sizes them.

**Features** are user-facing capabilities in product language. For each one:
- name and one-sentence description
- why it matters
- phase and MoSCoW priority
- dependencies on other features
- **source citations** (section + quote). These are shown as evidence, but a fuzzy or missing quote no longer blocks anything.

Technical details are kept, but not as titles:
- NFRs ("first token within 800 ms", "filter Chroma by user_id") become **quality notes** on the feature they constrain.
- Notes that don't fit any feature form a single "Quality and security" feature.
- The developer still sees every constraint on the task detail; it just isn't the planning unit.

A **coverage check** runs per *source section* instead of per requirement. Every included section must feed at least one feature or be marked "context only". This makes "8 requirements from an 8-page PRD" visible as a gap.

Presence, expected roughly 15–20 features, for example:
- Phase 1: Sign up & sign in · Chat screen with live replies · Backend and database setup
- Phase 2: Conversation memory · Memory search quality check
- Phase 3: Mood detection · Buddy and Guide conversation modes
- Phase 4: Crisis safety response · Voice messages · Weekly activity notification · End-to-end testing & demo

UI: a board with one column per phase. Features can be dragged between phases, edited, merged, split or deleted. The phase header shows capacity vs. estimated effort once step 4 has run.

### Step 4: Tasks per feature (replaces "Backlog")

- One model call per feature, which avoids the "module" grouping problem. Each feature gets **3–8 tasks**, in order, that together deliver it.
- Each task has:
  - title in plain product language
  - short description of what to do
  - ordered steps (2–6 bullets)
  - acceptance criteria (2–5)
  - **estimate in working days**: 0.5, 1, 2 or 3. Anything larger must be split.
  - role
  - dependencies
- **Plain-language rules**, enforced by a checker plus one repair retry:
  - Reject titles that contain URL paths (`/api/v1/...`), code identifiers (`snake_case`, `CamelCase` classes), file names, or numbers with units ("800ms").
  - These belong in the description or quality notes.
  - The prompt includes do/don't pairs. Example: "Implement TTFT endpoint" ✗ → "Show AI replies word by word as they stream in" ✓.
- **No silent drops.** If a feature ends up with no tasks after the retry, it shows "WIPit couldn't break this feature down" plus the reason, with **Retry** and **Add tasks manually** buttons.
- Owner suggestions reuse the existing `assign_batch`, unchanged.

### Step 5: Schedule (new, deterministic: no AI)

A list scheduler in `app/core/scheduler.py`. These are pure functions, so they're easy to test.

1. **Phase windows.** Use the document's roadmap dates if present. Otherwise split the start→deadline window across phases in proportion to their estimated effort, with a minimum of 2 working days per phase. The PM can edit phase end dates, e.g. "Phase 2: 4 days".
2. **Task order.** Topological by dependencies, then phase, then MoSCoW, then feature order.
3. **Placement.** Each task goes to its assignee, or the earliest-free member with the right role, starting at the earliest working day after its dependencies finish, inside its phase window. A 2-day task gets `planned_start` and `planned_end`. Tasks are at most 3 days, so a date range is enough and no per-day table is needed.
4. **Overload detection.** If a phase's work doesn't fit its window × capacity, show it plainly. For example: "Phase 3 needs 14 person-days but has 10. Move 'Voice messages' to Phase 4, extend Phase 3 by 2 days, or add a person." Each option is one click.
5. **Re-planning.** When the board opens, and daily, unfinished tasks whose end date has passed move forward. Their dependents move with them, and the phase shows "2 days behind". Tasks are never silently moved into a later phase; the PM gets a prompt instead.

## 3. Data model (Alembic migration `0012_planning`)

New tables. All are scoped by `project_id` or `draft_id`, like requirements are today.

```
project_plans  id, project_id|draft_id, brief (JSON), start_date, deadline, working_days ("MTWTF"),
               hours_per_day, holidays (JSON), timeline_source (DOCUMENT|PM), status, created_at
plan_phases    id, plan_id, ordinal, name, goal, start_date, end_date, source (JSON citation)
features       id, plan_id, phase_id, key ("F-3"), name, description, user_value, priority (MUST/SHOULD/COULD),
               quality_notes (JSON), sources (JSON citations), depends_on (JSON), status, ordinal, decision_id
```

Added columns:

```
task_proposals  + feature_id, estimate_days, steps (JSON)
tasks           + phase_id, feature_id, estimate_days, steps (JSON), planned_start, planned_end
```

The existing `requirements` table and its quote verification stay in place, so old projects keep working. New projects use features. `RequirementTaskLink` is unchanged. A `FeatureTaskLink` isn't needed because `tasks.feature_id` covers it.

## 4. API (new router `app/api/planning.py`)

```
POST /planning/{scope}/understand        -> job; returns brief
PUT  /planning/{scope}/brief
GET/PUT /planning/{scope}/timeline
POST /planning/{scope}/features          -> job; phases + features
PATCH/POST/DELETE /planning/features/{id}   (edit, move phase, merge, split)
POST /planning/{scope}/tasks             -> job; per-feature tasks (optional feature_ids to redo some)
POST /planning/{scope}/schedule          -> deterministic; returns per-task dates + overload warnings
GET  /tasks?due=today|week|overdue&phase_id=&feature_id=
```

Long steps run as jobs through the existing `job_worker`, so the UI keeps its progress indicator.

## 5. UI changes

- **Onboarding step 4 / Requirements view.** The stages become Documents → Understand → Timeline → Plan → Tasks → Schedule. `ScopeFlow.tsx` already has the stage stepper; it gains three stages.
- **Board**
  - Filter bar gains **Today**, **This week**, **Overdue**, **Phase ▾** and **Feature ▾**. Today is the default once a schedule exists.
  - Cards show a phase chip, due date and estimate.
  - A thin phase strip above the columns shows progress and days left.
- **New "Timeline" view** in the sidebar: phases as rows with feature bars across dates (a simple Gantt in CSS grid, no charting library), plus the overload warnings.
- **Task drawer** gains steps, quality notes, planned dates, and a "Why this task" link back to the feature and its source quotes.

## 6. Fixes that ship first, independent of the new flow

1. **PDF text quality** (`core/ingestion/extract.py`, `sectioning.py`)
   - Try pypdf `extraction_mode="layout"`, falling back to plain mode.
   - Replace `�` bullets with `•`.
   - Re-join hyphenated line breaks (`execu-\ntion` → `execution`).
   - Join wrapped lines into paragraphs.
   - Detect TOC lines (dot leaders or a trailing page number right after a numbered heading) and skip them as headings.
   - Restore missing spaces at lower→Upper and letter→digit boundaries only where the merged token isn't in the original text. A bundled dictionary-free heuristic, tested on the Presence PDF.
2. **Model check.** At the start of any planning job, warn the user in the UI if the chosen model is under ~7B or the cloud route was skipped. Example: "Using a small local model (qwen2.5:1.5b). Results will be rough. Add a Gemini key or use qwen2.5:7b+."
3. **No silent drops** in `validate_tasks` / `decompose`. Every dropped item gets a recorded reason, shown in the UI.

## 7. Quality check

Add Presence_PRD.pdf and `docs/sample_prd.md` as fixtures in `app/evaluation/`, with expected ranges:

- Presence: ≥ 14 features across 4 phases matching §8, ≥ 3 tasks per feature, 0 task titles failing the plain-language checker, every included section covered, schedule fits 8 weeks with a 3-person team.
- Scheduler unit tests: dependencies respected, no member over capacity on any day, weekends skipped, overload reported, slip propagation.

## 8. Build order

| Milestone | Scope | Rough size |
|-----------|-------|-----------|
| M0 | Fixes from §6 (PDF cleanup, model warning, no silent drops) | 1 day |
| M1 | Migration 0012, brief + timeline extraction, Understand/Timeline stages | 2–3 days |
| M2 | Phases + features generation, coverage by section, Plan stage UI | 3 days |
| M3 | Per-feature tasks, plain-language checker, Tasks stage UI | 2 days |
| M4 | Scheduler + overload/replan, Schedule stage UI | 3 days |
| M5 | Board filters (Today/Phase/…), Timeline view, task drawer additions | 2–3 days |
| M6 | Evaluation fixtures + tests; old-flow compatibility check | 1–2 days |

## 9. Decisions needed before starting

1. **Model.** Results depend on this more than on anything else above. Options: add a Gemini key (already wired up; the project must also allow cloud processing of documents), switch the local model to `qwen2.5:7b` or larger, or both.
2. **Working calendar default.** Mon–Fri, or every day? Student projects often work weekends.
3. **Existing projects.** Leave them on the requirements flow, or offer a one-click "re-plan with phases" that converts them?
4. **Estimates.** Days per task (proposed), or keep S/M/L and map them to 1/2/3 days?
