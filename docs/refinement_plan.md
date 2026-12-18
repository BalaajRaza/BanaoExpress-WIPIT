# WIPIT System Refinement & Experience Overhaul Plan

**Document Reference:** PLAN-UX-ENG-2026-v2.0  
**Target Milestone:** Post-Core UX, Workflow & Architecture Refinement  
**Foundation Inputs:**  
- Field Feedback Survey (12 Software Engineers & PMs — `docs/form_feedback.md`)  
- Gate 1 AI Product Charter & Industry Competitive Analysis (`docs/Gate 1_ AI_PRODUCT_CHARTER.pdf`)  
- Milestone 4 Benchmark & Hardening Deliverables (`docs/milestone4_benchmark_report.md`)  
**Status:** Approved for Implementation  

---

## 1. Executive Summary & Problem Diagnosis

While WIPIT's underlying core engine is complete—supporting autonomous local Git interception, two-stage semantic reconciliation, PRD parsing, and real-time live events—the **current user experience lacks progressive guidance, project isolation, contextual explainability, and proactive intelligence**.

### Key Friction Points Identified:
1. **The "Blank Slate" Onboarding Problem:** First-time users are dropped directly into a workspace without understanding what WIPIT does or how to configure their initial project.
2. **The "Black-Box AI" Trust Deficit:** When the system reconciles a task, users need clear, verifiable **"receipts"** (citing specific commit diffs, touched files, and satisfied acceptance criteria).
3. **The "Single-Project" Limitation:** Real software teams manage multiple distinct applications, microservices, and client repositories. WIPIT must support isolated, multi-project workflows with scoped history.
4. **Dependency Blindness:** Teams report that 50% of sprint failures stem from hidden blockers where Task B depends on an uncompleted Task A. WIPIT must surface downstream risk proactively.
5. **No Predictive Intelligence:** WIPIT is purely reactive — it doesn't forecast which tasks are at risk of delay, or summarize project health for standups.
6. **No Discoverability or Navigation:** No global search, no command palette, no keyboard shortcuts — power users have no fast paths through the interface.
7. **Silent Operation:** If the user isn't looking at the browser tab, they miss everything. No toast notifications, no browser push, no alert delivery mechanism.

This document establishes the end-to-end blueprint to transform WIPIT into a modern, delightful, and enterprise-ready coordination platform inspired by the ergonomics of Airtable and Linear.

---

## 2. Synthesis of Empirical Field Feedback (`form_feedback.md`)

Our survey of 12 active software engineers, technical leads, and project managers highlighted **seven** critical operational imperatives:

```
┌──────────────────────────────────────────────────────────────────────────────────┐
│                         CORE VOICES FROM THE FIELD                               │
├──────────────────────────────┬──────────────────┬────────────────────────────────┤
│ Survey Finding               │ Metric / Evidence│ Product Architecture Need      │
├──────────────────────────────┼──────────────────┼────────────────────────────────┤
│ Demand for Explainability    │ 75% (9/12)       │ AI decisions must cite commit  │
│                              │                  │ hashes, diff hunks, and        │
│                              │                  │ acceptance criteria.           │
│                              │                  │                                │
│ Dependency & Blocker Blunders│ 50% (6/12)       │ Proactive downstream risk      │
│                              │                  │ calculation before daily       │
│                              │                  │ standups occur.                │
│                              │                  │                                │
│ Reversibility & Human Gates  │ 58% (7/12)       │ Mandatory 1-click "Undo" and   │
│                              │                  │ PM approval for edge cases     │
│                              │                  │ (< 0.85 confidence).           │
│                              │                  │                                │
│ Status Summarization &       │ 42% (5/12)       │ Auto-generated progress        │
│ Automated Reporting          │                  │ summaries and standup reports   │
│                              │                  │ from reconciliation data.      │
│                              │                  │                                │
│ Predictive Risk Detection    │ 42% (5/12)       │ Flag tasks at risk of delay    │
│                              │                  │ before they actually stall.    │
│                              │                  │                                │
│ Tool Fatigue & Fragmentation │ Qualitative quote│ Passive Git listening;         │
│                              │                  │ eliminate manual ticket update  │
│                              │                  │ chores.                        │
│                              │                  │                                │
│ Surveillance Anxiety         │ Qualitative quote│ "Developer Shield" stance;     │
│                              │                  │ strictly zero velocity         │
│                              │                  │ rankings or dev scoring.       │
└──────────────────────────────┴──────────────────┴────────────────────────────────┘
```

---

## 3. The 4-Stage Progressive Onboarding Experience (Airtable-Class)

Instead of presenting an empty Kanban board, WIPIT will introduce a seamless, interactive **"Project Genesis"** onboarding journey with a visible **progress stepper** (`Stage 1 of 4 → 2 of 4 → 3 of 4 → 4 of 4`).

```
Stage 1: Intent & Archetype  ──▶  Stage 2: Context & Ingestion  ──▶  Stage 3: Repo & Team Link  ──▶  Stage 4: Mission Control
   ("What are you building?")       (AI Deconstructs & Reviews)       (Map Git Authors & Roles)       (Live Autonomous Board)
```

### Stage 1: The Project Genesis Modal ("What are you building?")
- **Domain Archetypes (Prompt Templates):**
  - 🏦 **Fintech & Ledgers:** Pre-configures double-entry bookkeeping constraints, idempotency keys, Stripe/webhook tags, and audit logging.
  - 🚀 **B2B SaaS / Web Platform:** Pre-configures OAuth/JWT authentication, PostgreSQL multi-tenancy, REST endpoints, and analytics dashboards.
  - 📱 **Mobile & Real-Time Sync:** Pre-configures offline caching, WebSocket state synchronization, and push notifications.
  - ⚡ **Microservices & API Mesh:** Pre-configures gRPC interfaces, Docker containers, Kubernetes deployments, and Kafka event streams.
  - 📄 **Custom / Blank Canvas:** For greenfield projects and exploratory prototypes.

- **How Archetypes Work (Technical Clarification):**
  Archetypes do **not** generate pre-baked tasks. They configure the **LLM system prompt context** for all downstream AI operations in this project:
  - Domain-specific terminology and vocabulary (e.g., "ledger," "double-entry" for Fintech)
  - Default priority weight heuristics (e.g., security tasks default to CRITICAL in Fintech)
  - Tag vocabularies for intent extraction (e.g., "idempotency," "webhook" recognized as domain keywords)
  - When combined with a PRD upload in Stage 2, the archetype shapes *how* the LLM interprets the PRD.
  - When used alone with a natural language intent, the archetype shapes the initial skeleton generation.

- **Natural Language Intent Input:**
  - Users can enter a 1-2 sentence prompt (e.g., *"Building an autonomous billing microservice with Redis token blacklisting"*).
  - The local LLM generates an architectural skeleton and preliminary task backlog.
  - This runs immediately on "Continue to Stage 2" — the result is presented in Stage 2 for review.

### Stage 2: Context & Specification Ingestion
- **Document Drag-and-Drop:**
  - Ingest PDF, Markdown (e.g., `sample_prd.md`), or raw text requirements.
  - If the user already provided a natural language intent in Stage 1, the PRD supplements (not replaces) the skeleton — the LLM merges both.
- **Interactive Plan Review Matrix:**
  - Prior to writing to the board, the AI renders an editable deconstruction table:
    * **Module Breakdown:** (e.g., Auth, Storage, UI, Infrastructure).
    * **Atomic Tasks:** With editable titles, priorities (`CRITICAL`, `HIGH`, `MEDIUM`), and assigned roles (`BACKEND`, `FRONTEND`, `DEVOPS`).
    * **Acceptance Criteria Preview:** 2–5 verifiable bullet points per task.
    * **Dependency Inferences:** Early detection that *Task #3 requires Task #1*.
    * One-click task inclusion/exclusion checkboxes.

### Stage 3: Repository & Team Affinity Mapping
- **Local Git Repository Linkage:**
  - Select or create a local repository folder.
  - Automatic verification of Git status and one-click post-commit hook installation.
- **Team Affinity Mapping:**
  - Map discovered Git commit authors (`david@team.com`, `ali@team.com`) to defined roles.
  - Activates WIPIT's **Author Affinity Boost (+0.10)** to prevent cross-developer misattribution.

### Stage 4: Launch into Autonomous Mission Control
- Kanban board instantly populates with categorized tasks.
- Prominent status indicator confirms:
  `Autonomous Observer: ACTIVE • Tracking branch: main • 100% Local Air-Gap (Zero Egress)`

### Empty State Design (All Views)
Every view in the application must have a purposeful empty state that guides the user to the correct next action rather than showing a blank page:
- **Kanban Board (no tasks):** "No tasks yet. Start by creating a project with the Project Genesis wizard." + CTA button.
- **Commits View (no repo linked):** "Link a Git repository to start tracking commits." + link to Repo settings.
- **Review Queue (no pending reviews):** "All clear — no reconciliations need your attention." + green checkmark.
- **Team View (no members):** "Add your first team member to enable author affinity matching." + Add Member CTA.
- **Overview / Pulse (no activity):** "Waiting for first commit... Push code to your linked repository to see WIPIT in action."

---

## 4. Multi-Project Architecture & Scoped Workspaces

To support real-world agency and enterprise use, WIPIT will elevate **Projects** to primary entities.

```
                      ┌────────────────────────────────┐
                      │    Top-Left Project Switcher   │
                      │  [ Chronos Financial Ledger ▼ ]│
                      └───────────────┬────────────────┘
                                      │
           ┌──────────────────────────┼──────────────────────────┐
           ▼                          ▼                          ▼
┌─────────────────────┐    ┌─────────────────────┐    ┌─────────────────────┐
│ Project A (Chronos) │    │ Project B (WIPIT)   │    │ + Create New Project│
│ • Local Repo Path   │    │ • Local Repo Path   │    │ • Archetype Picker  │
│ • Tasks & Columns   │    │ • Tasks & Columns   │    │ • PRD Ingestion     │
│ • Isolated Commits  │    │ • Isolated Commits  │    │ • Repo Linkage      │
│ • Project Audit Log │    │ • Project Audit Log │    └─────────────────────┘
│ • Project Settings  │    │ • Project Settings  │
└─────────────────────┘    └─────────────────────┘
```

### Architectural & Database Specifications:

1. **Schema Extension (`projects` table):**
   ```sql
   CREATE TABLE projects (
       id TEXT PRIMARY KEY,               -- UUID
       name TEXT NOT NULL,
       description TEXT,
       archetype TEXT DEFAULT 'CUSTOM',   -- FINTECH | SAAS | MOBILE | API | CUSTOM
       repo_id TEXT REFERENCES repositories(id) ON DELETE SET NULL,
       default_branch TEXT DEFAULT 'main',
       settings_json TEXT DEFAULT '{}',   -- Project-scoped config overrides (see §4.2)
       created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
       updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
   );
   ```
   > **Note on `repo_id` nullability:** A project may exist without a linked repository during onboarding (Stages 1-2 happen before Stage 3 repo linkage). Once linked, the repo becomes the project's Git observer target. `ON DELETE SET NULL` allows a project to survive repo unregistration — the user is prompted to re-link.

2. **Scoped Relations:**
   - Tasks, Commits, Reconciliations, and Audits are strictly indexed by `project_id`.
   - A new `project_id` foreign key column is added to `tasks`, `commits`, and `reconciliations` tables.
   - Switching projects in the top-left dropdown re-scopes the Kanban board, Story Matrix, Commits Stream, and Review Desk without page reloads.

3. **Database Migration Strategy:**
   - An Alembic migration script adds the `projects` table and the `project_id` FK columns.
   - Existing data (if any) is auto-migrated to a default "Untitled Project" created during migration.
   - Migration is idempotent — running it twice is a no-op.

### 4.2 Per-Project Settings & Configuration Overrides

The `settings_json` column on `projects` stores project-scoped overrides that take precedence over the global `wipit.toml` configuration:

```json
{
  "auto_transition_threshold": 0.90,
  "review_flag_threshold": 0.65,
  "tracked_branches": ["main", "develop"],
  "auto_transition_enabled": true,
  "observer_mode": "hook",
  "archetype_context": "fintech"
}
```

- **Access Path:** Project Switcher dropdown → gear icon → "Project Settings" panel.
- **Fallback:** Any key not present in `settings_json` falls back to `wipit.toml` global defaults.
- **Validation:** Settings are validated against a Pydantic schema before persistence.

---

## 5. Explainability & The "Receipts" System

To eliminate the "black box" skepticism identified in 75% of survey responses, every autonomous decision will present tangible evidence.

### Components of the Evidence Card:
1. **The "Why" Rationale:**
   - Clear, natural language explanation generated during reconciliation:
     > *"Commit `c7d010f` by David K implemented `validate_token()` and token expiration checking, directly fulfilling Acceptance Criteria #1 and #2."*
2. **Verifiable Receipts:**
   - **Clickable Commit Hash:** Opens the commit summary modal.
   - **Touched File Links:** Direct paths to modified code (e.g., `backend/auth/jwt_handler.py`).
   - **Matched Criteria Badges:** Green checkmarks against satisfied acceptance criteria.
   - **Confidence Score Meter:** Visual breakdown of Stage 1 Vector Pre-filter score + Stage 2 LLM Judge score.
3. **One-Click "Inspect Code Diff":**
   - Seamlessly opens the Code Intelligence AST diff viewer, highlighting the exact lines of code that triggered the status transition.

---

## 6. Proactive Dependency Radar & Blocker Alerting

50% of survey respondents identified blocked tasks as their primary operational failure mode.

```
       [ TASK-AUTH-01 ] ──(Required by)──▶ [ TASK-LOGIN-UI-03 ]
       Status: IN_PROGRESS                 Status: TO_DO (BLOCKED)
       Owner: David (Backend)              Owner: Ali (Frontend)
```

### Features to Implement:
1. **Task Dependency Schema:**
   - Extend tasks with `blocked_by TEXT DEFAULT '[]'` and `blocks TEXT DEFAULT '[]'` (JSON arrays of task IDs).
   - Dependency relationships can be set manually (in TaskDrawer) or inferred during PRD ingestion (Stage 2).
2. **Visual Dependency Badges on Kanban Cards:**
   - Red Pill: `⛔ Blocked by: TASK-AUTH-01`
   - Green Pill: `⚡ Unblocks: 2 Downstream Tasks`
3. **Proactive Dependency Hazard Alerts:**
   - If Ali pushes a commit for `TASK-LOGIN-UI-03` while `TASK-AUTH-01` is still incomplete, WIPIT surfaces an inline warning banner:
     > ⚠️ **Downstream Hazard:** Frontend code committed for Login UI, but backend JWT token endpoint remains unmerged.

---

## 7. Predictive Risk Radar & Delay Forecasting

42% of respondents wanted proactive identification of tasks at risk of delay. Unlike the Dependency Radar (which is structural), the Risk Radar uses **temporal and behavioral heuristics** to forecast stalls.

### Risk Signals (No LLM Required — Pure Heuristics):

| Signal | Detection Logic | Risk Level |
|---|---|---|
| **Stale Task** | Task has been `IN_PROGRESS` for > N days with zero matching commits | 🟡 AMBER |
| **Orphaned Blocker** | Task in `blocked_by` chain has no assignee | 🔴 RED |
| **Unstarted Critical** | Task with priority `CRITICAL` or `HIGH` still in `TO_DO` after 40% of sprint elapsed | 🟡 AMBER |
| **Deep Dependency Chain** | Task has dependency chain depth > 3 (transitive) | 🟡 AMBER |
| **Ghost Developer** | Assigned developer has zero commits in the last N days across all their tasks | 🔴 RED |

### UI Presentation:
- **Kanban Card Pills:** Amber/red warning pill on at-risk task cards (e.g., `⏰ Stale: 5 days, no commits`).
- **Risk column in Project Pulse** (§8): Summary of all at-risk tasks with their specific signal.
- **N is configurable** per project via Project Settings (default: 3 days for stale, 5 days for ghost developer).

---

## 8. Project Pulse — Status Summarization & Progress Intelligence

42% of respondents wanted automated status summarization. WIPIT will generate natural-language progress summaries from its own reconciliation audit trail.

### Project Pulse Dashboard Widget:

```
┌─────────────────────────────────────────────────────────────────────┐
│  📊 PROJECT PULSE  •  Chronos Financial Ledger  •  This Week       │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Sprint Completion: ██████████░░░░░░ 62% (18/29 tasks)             │
│                                                                     │
│  This Week:                                                         │
│  • 4 tasks moved to DONE (3 auto-transitioned, 1 PM-approved)     │
│  • 2 blockers resolved (AUTH-01 unblocked LOGIN-UI-03)             │
│  • 1 task at risk: AUTH-03 — no commits in 5 days (assigned: Ali)  │
│  • 7 commits processed, 2 flagged for review                       │
│                                                                     │
│  AI-Generated Standup Summary:                                      │
│  "Backend authentication module is 80% complete. The token          │
│   refresh endpoint (AUTH-03) has stalled and may block the          │
│   frontend login flow. Frontend dashboard work is on track."        │
│                                                                     │
│  [📋 Copy Standup Summary]  [📄 Export Weekly Report]               │
└─────────────────────────────────────────────────────────────────────┘
```

### Implementation Details:
1. **Data Source:** All data is derived from existing `tasks`, `commits`, and `reconciliations` tables — no new data collection needed.
2. **AI Summary Generation:** The natural-language standup summary is generated by the local LLM from a structured prompt containing task status counts, recent transitions, and risk signals. Falls back to a template-based summary if Ollama is offline.
3. **Velocity Tracking:** Sprint completion percentage over time (tasks completed per day/week). Displayed as a simple progress bar — **never broken down per developer** (Developer Shield).
4. **Exportable:** "Copy Standup Summary" copies a plaintext standup report to clipboard. "Export Weekly Report" downloads a Markdown file.
5. **Location:** Embedded as the top widget in the Overview/Dashboard view, and accessible as a collapsible card on the Kanban board view.

---

## 9. Search, Navigation & Power-User Workflows

Every established PM tool provides fast navigation. WIPIT will implement a **Command Palette** and global search.

### 9.1 Command Palette (`Ctrl+K` / `Cmd+K`)

A modal overlay that provides instant access to:
- **Search Tasks:** by title, description, acceptance criteria text, or task ID.
- **Search Commits:** by SHA prefix, commit message, or author.
- **Search Team Members:** by name, email, or role.
- **Quick Actions:** "Create Task," "Scan Repository," "Open Review Queue," "Switch Project."
- **View Navigation:** Jump to any sidebar tab by name.

```
┌──────────────────────────────────────────────────┐
│  🔍  Search tasks, commits, or actions...        │
├──────────────────────────────────────────────────┤
│  📋 Tasks                                        │
│    AUTH-01  Implement JWT middleware    IN_PROGRESS│
│    AUTH-03  Token refresh endpoint     TO_DO      │
│  ────────────────────────────────────────────     │
│  🔀 Commits                                      │
│    c7d010f  "Add token validation"    David K     │
│  ────────────────────────────────────────────     │
│  ⚡ Quick Actions                                 │
│    Create New Task                                │
│    Switch Project                                 │
│    Open Review Queue                              │
└──────────────────────────────────────────────────┘
```

### 9.2 Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+K` / `Cmd+K` | Open Command Palette |
| `Ctrl+N` | Create New Task |
| `Ctrl+Shift+P` | Switch Project |
| `Escape` | Close drawer / modal / palette |

### 9.3 Filtered Views on Kanban Board

- Filter pills above the Kanban board: **Assignee**, **Priority**, **Status**, **Risk Level**.
- Active filters persist per session and are scoped to the current project.

---

## 10. In-App Notification & Alert Delivery

WIPIT operates silently unless the user is looking at the browser tab. This section addresses alert delivery.

### Toast Notification System:
- Leverages the existing **SSE event stream** (`useSSE.ts` hook) — no new backend infrastructure needed.
- Critical events trigger a non-blocking toast notification in the bottom-right corner:

| Event | Toast Style | Auto-Dismiss |
|---|---|---|
| Task auto-transitioned to DONE | ✅ Green | 8 seconds |
| Reconciliation flagged for review | 🟡 Amber | Persistent (click to dismiss) |
| Blocker hazard detected | 🔴 Red | Persistent |
| Repository scan completed | ℹ️ Blue | 5 seconds |

### Browser Push Notifications (Stretch):
- For critical events (blocker hazards, tasks stuck for N days), request browser notification permission and fire native OS notifications.
- This ensures the PM is alerted even when WIPIT's tab is not in focus.
- Enabled/disabled per project in Project Settings.

---

## 11. Activity Feed — Unified Project Timeline

A chronological, unified view of all project activity — serving as a living project changelog.

### Feed Entry Types:
- **Task Transition:** `AUTH-01 moved from TO_DO → IN_PROGRESS (auto, confidence: 0.91)`
- **Commit Processed:** `c7d010f by David K — "Add token validation" → matched AUTH-01`
- **Review Decision:** `PM approved reconciliation for AUTH-01 (commit c7d010f)`
- **Blocker Event:** `LOGIN-UI-03 marked as BLOCKED by AUTH-01`
- **Human Override:** `PM manually moved STORAGE-02 from IN_PROGRESS → DONE`

### UI:
- Accessible from a dedicated "Activity" tab in the sidebar.
- Each entry is timestamped, filterable by type (AI actions, human actions, all), and links to the relevant task/commit.
- Distinct from the existing Audit View: the Activity Feed is narrative and user-friendly, while Audit View remains the technical immutable log.

---

## 12. Bulk Operations

When the board grows beyond 20+ tasks, PMs need efficient multi-task management.

### Supported Bulk Actions:
- **Multi-select** tasks on the Kanban board via checkboxes (hold `Shift` for range select).
- **Bulk reassign:** Change assignee for all selected tasks.
- **Bulk reprioritize:** Set priority for all selected tasks.
- **Bulk move:** Move all selected tasks to a different column/status.
- **Bulk delete:** With confirmation modal.

### UI Trigger:
- A floating action bar appears at the bottom of the screen when 2+ tasks are selected:
  `3 tasks selected  |  [Reassign ▼]  [Priority ▼]  [Move ▼]  [Delete]  |  [× Clear Selection]`

---

## 13. Reversibility, Governance & The "Developer Shield"

### One-Click Reversibility (Undo Safeguard):
- In both the Task Drawer and PM Review Desk, every AI-applied transition includes an **"Undo Transition"** action.
- Reverting a task restores its prior state (`DONE` → `IN_PROGRESS`) and writes a `HUMAN_OVERRIDE` entry into the immutable reconciliation audit trail.

### Safe Decision Thresholds:
- **Score ≥ 0.85 + LLM Recommends DONE:** Autonomous transition to `DONE` (or `IN_REVIEW` if on a feature branch).
- **0.60 ≤ Score < 0.85:** Flagged for Human-in-the-Loop review in the PM Review Desk.
- **Score < 0.60:** Commit logged as unmatched; zero board mutation.

### The "Developer Shield" Philosophy:
- Surveyed engineers expressed anxiety that AI tracking could be used for punitive micromanagement.
- WIPIT strictly guarantees:
  - **No lines-of-code metrics or commit volume rankings.**
  - **No individual productivity scoring.**
  - **Automatic Blocker Attribution:** Proves to management that a developer's delay was caused by an upstream blocker, shielding engineers during sprint retrospectives.
  - **Project Pulse reports team-level velocity only** — never broken down per individual.

---

## 14. Spec Drift Detection (Stretch Feature)

5/12 respondents noted that keeping documentation aligned with active development is difficult. WIPIT already ingests PRDs and embeds task descriptions — it can detect when code evolution diverges from original specifications.

### How It Works:
- When a task is marked `DONE`, its acceptance criteria embeddings are compared against the original PRD section embeddings.
- If semantic similarity drops below a threshold (indicating the implementation diverged from spec), a **"Spec Drift"** warning is surfaced:
  > ⚠️ **Spec Drift Detected:** Task AUTH-01 was completed, but the implementation (JWT with RSA-256) diverges from the PRD specification (HMAC-SHA256). Review the PRD for accuracy.
- The PM can either update the PRD or acknowledge the drift.

### Scope:
- This is a **stretch feature** — implemented only after Phases 1-4 are complete and stable.
- Uses existing embedding infrastructure — no new models or dependencies.

---

## 15. Phase-by-Phase Technical Implementation Roadmap

```
  Phase 1: Multi-Project Architecture & Foundation
    ├── Backend: Projects model, Alembic migration (add projects table + project_id FKs)
    ├── Backend: Project CRUD endpoints, per-project settings override logic
    ├── Backend: Migrate existing data to default project during migration
    ├── Frontend: Top-left Project Switcher dropdown, project-scoped state management
    ├── Frontend: Command Palette (Ctrl+K) with global search across tasks/commits
    ├── Frontend: Empty state designs for all views (Kanban, Commits, Reviews, Team, Overview)
    └── Frontend: Keyboard shortcut handler registration

  Phase 2: Airtable-Style Guided Onboarding ("Project Genesis")
    ├── Backend: Archetype scaffold endpoints, LLM system prompt templates per archetype
    ├── Backend: Archetype-aware PRD ingestion (archetype context shapes LLM interpretation)
    ├── Frontend: 4-stage Genesis Modal with progress stepper indicator
    ├── Frontend: Archetype selector cards (Stage 1)
    ├── Frontend: Interactive Plan Review Matrix with edit/include/exclude (Stage 2)
    ├── Frontend: Repository linker + Team Affinity mapper (Stage 3)
    └── Frontend: Launch animation + autonomous observer status indicator (Stage 4)

  Phase 3: Explainability, Evidence Cards & Reversibility
    ├── Frontend: TaskDrawer Evidence Card with clickable commit/diff links
    ├── Frontend: Confidence score breakdown meter (Stage 1 + Stage 2 visual)
    ├── Frontend: Matched acceptance criteria badges (green checkmarks)
    ├── Frontend: One-click "Undo Transition" with API rollback hook
    ├── Frontend: Toast notification system (leveraging existing SSE)
    └── Frontend: Activity Feed timeline view

  Phase 4: Intelligence Layer — Dependencies, Risk Radar & Project Pulse
    ├── Backend: Task dependency schema (blocked_by, blocks JSON columns + Alembic migration)
    ├── Backend: Dependency graph builder and blocker hazard detection logic
    ├── Backend: Risk Radar heuristics engine (stale task, orphaned blocker, ghost developer)
    ├── Backend: Project Pulse summary generation endpoint (LLM + template fallback)
    ├── Frontend: Kanban card dependency badges (blocked/unblocks pills)
    ├── Frontend: Blocker hazard warning banners (inline)
    ├── Frontend: Risk Radar pills on at-risk task cards
    ├── Frontend: Project Pulse dashboard widget with standup summary + export
    ├── Frontend: Kanban filter pills (assignee, priority, risk level)
    └── Frontend: Bulk operations (multi-select, reassign, reprioritize, move, delete)

  Phase 5 (Stretch): Advanced Intelligence
    ├── Backend: Spec Drift detection via embedding comparison against original PRD
    ├── Frontend: Spec Drift warning cards on completed tasks
    └── Frontend: Browser push notification support for critical alerts
```

---

## 16. Deliverables & Definition of Done

### Functional Deliverables:
1. **Multi-Project Workspace:** Users can seamlessly create, switch between, and manage multiple projects with independent Git repositories, task boards, and project-scoped settings.
2. **Interactive Genesis Wizard:** A polished 4-stage onboarding modal featuring 5 archetype prompt templates, natural language project descriptions, PRD upload, and a progress stepper.
3. **Transparent Evidence Cards:** Every task transition displays explicit commit citations, satisfied acceptance criteria badges, confidence score breakdown, and a one-click "Inspect Diff" button.
4. **Active Dependency Badges:** Clear visual indicators on Kanban cards showing which tasks are blocked or unblocked, with proactive hazard alerts.
5. **Predictive Risk Radar:** Amber/red warning pills on at-risk tasks using temporal heuristics (stale, orphaned, ghost developer).
6. **Project Pulse:** Auto-generated standup summaries and sprint progress reports with copy-to-clipboard and Markdown export.
7. **Command Palette:** `Ctrl+K` global search across tasks, commits, and team members with quick actions.
8. **Toast Notifications:** Real-time in-app alerts for critical events via existing SSE infrastructure.
9. **Activity Feed:** Unified chronological project timeline showing all AI and human actions.
10. **Bulk Operations:** Multi-select tasks with floating action bar for batch reassign, reprioritize, move, and delete.

### Measurable Acceptance Criteria:
- **Onboarding completes in ≤ 6 interactions** (clicks/inputs) from first launch to populated Kanban board.
- **Evidence Card renders in < 200ms** after opening a TaskDrawer.
- **Command Palette search returns results in < 150ms** for projects with ≤ 500 tasks.
- **Dependency graph computes in < 1 second** for projects with ≤ 200 tasks.
- **Project Pulse summary generates in < 10 seconds** (LLM) or < 500ms (template fallback).
- **Toast notifications fire within 1 second** of the triggering SSE event.
- **Zero-regression test suite:** All existing `pytest backend/tests` pass with 100% green status after each phase.
- **All empty states implemented:** No view in the application shows a blank/broken page when data is absent.
