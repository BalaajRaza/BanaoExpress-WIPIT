# WIPIT (Work In Progress IT) — Master Product & Architecture Blueprint

> **Plan Version:** 2.0 — Reviewed & Hardened  
> **Last Updated:** 2025-11-05  
> **Primary Dev Hardware:** 8GB RAM, Intel Core i5 13th Gen, no discrete GPU  
> **Priority Module:** Semantic Reconciliation Engine (core-first, PRD ingestion deferred)

---

## 1. Executive Summary & Vision

**WIPIT** is an autonomous, privacy-preserving development coordination engine. It bridges the gap between raw codebase reality (Git history) and project management boards (Kanban / issue trackers) without demanding manual compliance from software developers.

### The Problem
Project management platforms (Jira, Linear, Asana, Monday) suffer from a fundamental flaw: **manual status updates degrade over time.** Developers forget to move tickets, misclassify progress, or batch updates right before standup meetings. Existing AI integrations (Linear MCP, Jira Automation) require developers to conform to rigid naming rules (`feat/PROJ-123`, `fixes #456`) or send sensitive source code diffs to third-party cloud LLM APIs (OpenAI, Anthropic), violating strict enterprise privacy, defense, and IP compliance mandates.

### The WIPIT Solution
- **Zero-Discipline Semantic Tracking:** Infers developer progress directly from Git code diffs and commit structures, regardless of whether commit messages are clean or completely vague (e.g., `"wip"`, `"patch"`, `"fixed bugs"`).
- **100% Local-First & Air-Gapped:** All LLM inference, embedding generation, and storage execute strictly on the local machine or internal intranet. No source code or metadata leaves the infrastructure.
- **Explainable Autonomous Reconciliation:** Automatically transitions task states while generating audit trace logs explaining *why* a transition occurred with verifiable confidence scores.

---

## 2. Competitive Differentiation Matrix

| Dimension | Linear / Jira + Copilot/MCP | GitHub Projects / GitKraken | WIPIT (Local-First Engine) |
| :--- | :--- | :--- | :--- |
| **Data Privacy** | Cloud APIs (diffs sent to remote servers) | Remote cloud dependency | **100% Local / Air-Gapped (Zero egress)** |
| **Developer Overhead** | Strict branch names & commit tags required | Manual drag-and-drop or PR link syntax | **Zero developer input required** |
| **Commit Tolerance** | Fails on messy or non-standard messages | Fails without explicit ticket IDs | **Semantic diff-first understanding** |
| **Git Agnostic** | Requires GitHub / GitLab SaaS APIs | Locked into specific platform ecosystems | **Direct `.git` object reader (Git native)** |
| **Auditability** | Static rule-based logs | Basic activity timestamps | **Chain-of-thought AI audit logs with confidence scores** |
| **Hardware Agility** | Cloud subscription required | Cloud subscription required | **Runs on CPU (8GB RAM) — no GPU required** |

---

## 3. System Architecture & Data Flow

```
                      ┌────────────────────────────────────────┐
                      │          Target Git Repository         │
                      │  (Local clone, bare repo, or worktree)  │
                      └───────────────────┬────────────────────┘
                                          │ Git Hook (post-commit)
                                          │ OR Background FS Watcher
                                          ▼
                      ┌────────────────────────────────────────┐
                      │           WIPIT Git Observer           │
                      │  • Commit discovery & SHA resolution   │
                      │  • Raw diff extraction (git CLI)       │
                      └───────────────────┬────────────────────┘
                                          │ Raw Git Diff + Metadata
                                          ▼
                      ┌────────────────────────────────────────┐
                      │       Diff Preprocessor & Sanitizer     │
                      │  • Noise elimination (lockfiles, bin)  │
                      │  • Size capping & hunk extraction      │
                      │  • High-entropy secret redactor        │
                      └───────────────────┬────────────────────┘
                                          │ Cleaned Diff Chunks
                                          ▼
                      ┌────────────────────────────────────────┐
                      │      Local Semantic Inference Unit      │
                      │  • Local LLM via Ollama                │
                      │  • Intent extraction prompt            │
                      │  • Structured JSON output              │
                      └───────────────────┬────────────────────┘
                                          │ Plain-English Intent Summary
                                          ▼
                      ┌────────────────────────────────────────┐
                      │     Two-Stage Reconciliation Engine     │
                      │  1. Embedding similarity (via Ollama)  │
                      │     -> Top-K candidate active tasks     │
                      │  2. LLM Cross-Verifier                 │
                      │     -> Confidence score (0.00 - 1.00)  │
                      │     -> State Transition Decision       │
                      └───────────────────┬────────────────────┘
                                          │ State Event + Audit Trace
                                          ▼
                      ┌────────────────────────────────────────┐
                      │       Local State & Board Manager      │
                      │  • SQLite (WAL Mode) persistence       │
                      │  • Task status update                  │
                      │  • Audit trail generation              │
                      └───────────────────┬────────────────────┘
                                          │ WebSocket / SSE Realtime Push
                                          ▼
                      ┌────────────────────────────────────────┐
                      │       WIPIT Developer & PM Board       │
                      │  • Kanban Board UI (React + Vite)      │
                      │  • Task Inspection & Reasoning Drawer  │
                      │  • Manual Override & HITL Feedback      │
                      └────────────────────────────────────────┘
```

---

## 4. Technology Stack Selection

### 4.1 Backend Engine & Core Logic
- **Language:** **Python 3.11+**
  - *Why:* Unrivaled local AI ecosystem (Ollama client, tokenizers, NumPy). Fast prototyping with strong typing support.
- **API Framework:** **FastAPI (ASGI)**
  - *Why:* High concurrency, automatic OpenAPI schemas, native async support for background Git monitoring tasks and SSE/WebSocket push to the UI.
- **Git Interaction:** **Native `git` CLI via `subprocess`** (primary), with optional `GitPython` wrapper for convenience.
  - *Why:* `git` is universally installed and works identically on Windows, macOS, and Linux. No C compilation required (unlike `pygit2`). Subprocess calls to `git diff`, `git log`, `git show` are fast and reliable.
  - *Fallback:* If `git` is not on PATH, WIPIT will detect this at startup and display a clear installation instruction.

### 4.2 Local AI & Inference Layer
- **LLM Inference Runtime:** **Ollama** (handles both chat completions AND embeddings in a single process).
- **LLM Model Tiers (by hardware):**

  | Tier | Hardware | Model | RAM Usage | Expected Latency |
  |---|---|---|---|---|
  | **Primary (your current laptop)** | 8GB RAM, i5-13th Gen, CPU | `qwen2.5-coder:1.5b` | ~1.5 GB | 3–8s per commit |
  | Stretch (laptop, if RAM permits) | 8GB RAM, CPU | `qwen2.5-coder:3b` | ~2.5 GB | 5–12s per commit |
  | Upgrade (lab machines, GPU) | 16-32GB RAM, RTX 4000 | `qwen2.5-coder:7b` | ~5 GB | <1.5s per commit |

  > **Design rule:** All development and testing MUST pass on Tier 1 (1.5B model on CPU). Larger models are a quality upgrade, never a requirement.

- **Embedding Generation:** **Ollama's `/api/embed` endpoint** using `nomic-embed-text` (274MB, 768-dim vectors).
  - *Why:* Shares Ollama's process — no separate PyTorch/sentence-transformers installation needed. Saves ~1.5GB RAM vs. loading a second ML framework. Fast on CPU (~20ms per text).
  - *Fallback alternative:* If higher quality is needed later, swap to `sentence-transformers` with `all-MiniLM-L6-v2` via ONNX Runtime (no PyTorch dependency, ~100MB).

- **Vector Similarity Computation:** **NumPy cosine similarity** over embeddings stored as BLOBs in SQLite.
  - *Why:* For boards with <500 active tasks, brute-force cosine similarity over NumPy arrays completes in <1ms. No vector database extension needed. Simple, debuggable, zero-dependency.

### 4.3 Storage & Persistence
- **Database:** **SQLite 3 with WAL (Write-Ahead Logging) mode**
  - *Why:* Single-file database (`wipit.db`), zero configuration, crash-resilient. Portable across development environments.
- **ORM / Query Builder:** **SQLAlchemy 2.0 (Synchronous)** with **Alembic** migrations.
  - *Why sync, not async:* WIPIT is a local single-user application. SQLite + async (`aiosqlite`) introduces subtle concurrency bugs with WAL mode for no performance benefit. FastAPI can run sync DB calls in threadpool executors transparently.

### 4.4 Frontend & Dashboard
- **Framework:** **Vite + React 18 (SPA, TypeScript)**
  - *Why Vite over Next.js:* WIPIT is a local-only app served from `localhost`. No SSR, no SEO, no edge functions needed. Vite is faster to build, simpler to configure, and produces a static bundle that FastAPI can serve directly.
- **UI Styling & Components:** **Tailwind CSS v4 + shadcn/ui + Lucide Icons**
- **Drag & Drop:** **`@dnd-kit/core`** for Kanban column drag-and-drop.
- **State Management & Data Fetching:** **TanStack Query (React Query)** + native SSE (`EventSource`) for live board updates.

### 4.5 Configuration
- **Format:** **`wipit.toml`** in the project root (user-editable, version-controllable).
- **Default configuration:**
  ```toml
  [general]
  host = "127.0.0.1"
  port = 8765
  database_path = "./data/wipit.db"

  [ollama]
  base_url = "http://localhost:11434"
  chat_model = "qwen2.5-coder:1.5b"
  embed_model = "nomic-embed-text"
  request_timeout_seconds = 120

  [reconciliation]
  auto_transition_threshold = 0.85
  review_flag_threshold = 0.60
  top_k_candidates = 3
  author_affinity_boost = 0.10

  [git_observer]
  mode = "hook"  # "hook" | "poll" | "watch"
  poll_interval_seconds = 30

  [sanitizer]
  max_diff_tokens = 4000
  redact_secrets = true
  ignored_extensions = [".lock", ".min.js", ".min.css", ".map", ".wasm", ".png", ".jpg", ".gif", ".ico", ".svg", ".woff", ".woff2", ".ttf", ".eot"]
  ignored_paths = ["node_modules/", "dist/", "build/", ".next/", "__pycache__/", ".venv/", "vendor/"]
  ```

---

## 5. Project Directory Structure

```
WIPIT/
├── plan.md                          # This master blueprint
├── initial_thoughts.md              # Early design notes
├── wipit.toml                       # Runtime configuration
├── README.md                        # Project overview & setup guide
├── .gitignore
│
├── backend/
│   ├── pyproject.toml               # Python project metadata & dependencies
│   ├── requirements.txt             # Pinned dependencies (pip)
│   ├── alembic.ini                  # DB migration config
│   ├── alembic/
│   │   └── versions/               # Migration scripts
│   │
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                  # FastAPI app factory & lifespan
│   │   ├── config.py                # Loads wipit.toml, env vars
│   │   ├── database.py              # SQLAlchemy engine, session, base
│   │   │
│   │   ├── models/                  # SQLAlchemy ORM models
│   │   │   ├── __init__.py
│   │   │   ├── repository.py
│   │   │   ├── user.py
│   │   │   ├── task.py
│   │   │   ├── commit.py
│   │   │   └── reconciliation.py
│   │   │
│   │   ├── schemas/                 # Pydantic request/response schemas
│   │   │   ├── __init__.py
│   │   │   ├── repository.py
│   │   │   ├── user.py
│   │   │   ├── task.py
│   │   │   ├── commit.py
│   │   │   └── reconciliation.py
│   │   │
│   │   ├── api/                     # FastAPI route handlers
│   │   │   ├── __init__.py
│   │   │   ├── deps.py              # Dependency injection (DB session, etc.)
│   │   │   ├── repositories.py
│   │   │   ├── users.py
│   │   │   ├── tasks.py
│   │   │   ├── commits.py
│   │   │   ├── reconciliations.py
│   │   │   ├── hooks.py             # Git hook webhook receiver
│   │   │   └── events.py            # SSE endpoint for live board updates
│   │   │
│   │   ├── core/                    # 🔥 RECONCILIATION ENGINE (priority module)
│   │   │   ├── __init__.py
│   │   │   ├── git_ops.py           # Git CLI wrapper (diff, log, show)
│   │   │   ├── diff_sanitizer.py    # Noise filter, secret redactor
│   │   │   ├── intent_extractor.py  # LLM-based diff summarization
│   │   │   ├── embeddings.py        # Ollama embedding + NumPy cosine sim
│   │   │   ├── reconciler.py        # Two-stage matching engine
│   │   │   └── llm_client.py        # Ollama HTTP client wrapper
│   │   │
│   │   └── services/                # Business logic orchestration
│   │       ├── __init__.py
│   │       ├── task_service.py
│   │       ├── commit_service.py
│   │       ├── reconciliation_service.py
│   │       └── git_observer.py      # Background watcher / polling daemon
│   │
│   └── tests/
│       ├── conftest.py              # Fixtures, test DB setup
│       ├── test_git_ops.py
│       ├── test_diff_sanitizer.py
│       ├── test_intent_extractor.py
│       ├── test_reconciler.py
│       └── test_api/
│           ├── test_tasks.py
│           └── test_commits.py
│
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── tailwind.config.ts
│   ├── index.html
│   └── src/
│       ├── main.tsx                  # App entry point
│       ├── App.tsx                   # Root layout & routing
│       ├── components/
│       │   ├── Board/
│       │   │   ├── KanbanBoard.tsx
│       │   │   ├── KanbanColumn.tsx
│       │   │   └── TaskCard.tsx
│       │   ├── TaskDetail/
│       │   │   ├── TaskDrawer.tsx
│       │   │   ├── AuditTrail.tsx
│       │   │   └── CommitLink.tsx
│       │   ├── HITL/
│       │   │   ├── ReviewQueue.tsx
│       │   │   └── ReviewCard.tsx
│       │   └── Layout/
│       │       ├── Sidebar.tsx
│       │       ├── Header.tsx
│       │       └── StatusBadge.tsx
│       ├── hooks/
│       │   ├── useTasks.ts
│       │   ├── useCommits.ts
│       │   └── useSSE.ts            # Live event stream hook
│       ├── services/
│       │   └── api.ts               # Axios/fetch wrapper for backend
│       └── types/
│           └── index.ts             # TypeScript interfaces mirroring Pydantic schemas
│
├── hooks/                           # Installable Git hooks
│   └── post-commit                  # Shell script for target repos
│
└── data/                            # Runtime data (gitignored)
    └── wipit.db                     # SQLite database
```

---

## 6. Detailed Component Specifications

### 6.1 Git Observer & Intercept Layer
The Git observer supports three non-invasive operating modes:

1. **Git Hook (`post-commit` / `post-merge`) — Default & Recommended:**
   - Lightweight shell script placed in the target repo's `.git/hooks/post-commit`.
   - Sends a non-blocking background HTTP trigger to the local WIPIT daemon:
     ```bash
     #!/bin/sh
     # .git/hooks/post-commit — installed by `wipit init <repo_path>`
     COMMIT_SHA=$(git rev-parse HEAD)
     REPO_PATH=$(git rev-parse --show-toplevel)
     AUTHOR_EMAIL=$(git log -1 --format='%ae' HEAD)
     BRANCH=$(git rev-parse --abbrev-ref HEAD)
     curl -s -X POST http://localhost:8765/api/v1/hooks/commit \
          -H "Content-Type: application/json" \
          -d "{\"commit_sha\": \"$COMMIT_SHA\", \"repo_path\": \"$REPO_PATH\", \"author_email\": \"$AUTHOR_EMAIL\", \"branch\": \"$BRANCH\"}" \
          >/dev/null 2>&1 &
     ```
   - **Windows variant:** A PowerShell `post-commit` hook is also generated for Windows-native Git installations.

2. **Polling Daemon (cross-platform fallback):**
   - Runs `git log --oneline -1` on a configurable interval (default: 30s).
   - Compares latest SHA against last-processed SHA stored in the database.
   - Triggered via: `wipit daemon --watch /path/to/repo`.

3. **Filesystem Watcher (advanced):**
   - Monitors `.git/refs/heads/` using Python `watchdog` library.
   - Lowest latency but higher resource usage. Optional.

### 6.2 Diff Preprocessing, Noise Filtering & Sanitization

**Implementation: `backend/app/core/diff_sanitizer.py`**

Raw diffs from real-world repositories are bloated with generated code, dependencies, and noise. Feeding unfiltered diffs into a 1.5B model exhausts its small context and degrades accuracy.

**Pipeline Steps:**
1. **Extract diff via Git CLI:**
   ```python
   # git_ops.py
   def get_commit_diff(repo_path: str, commit_sha: str) -> str:
       result = subprocess.run(
           ["git", "-C", repo_path, "diff", f"{commit_sha}~1", commit_sha],
           capture_output=True, text=True, timeout=30
       )
       return result.stdout
   ```

2. **File Path Filtering (configurable via `wipit.toml`):**
   - Drop hunks from paths matching `ignored_extensions` and `ignored_paths`.
   - Prioritize core source files: `.py`, `.ts`, `.js`, `.tsx`, `.jsx`, `.go`, `.java`, `.rs`, `.cpp`, `.c`, `.sql`, `.rb`.

3. **Size Capping:**
   - If filtered diff exceeds `max_diff_tokens` (default: 4000), truncate to the most-changed files first (sorted by lines added+deleted descending).
   - Include hunk headers (`@@ -line,count +line,count @@`) as structural anchors.

4. **Secret Redaction:**
   - Regex patterns for: API keys (`[A-Za-z0-9_-]{32,}`), AWS keys (`AKIA...`), private keys (`-----BEGIN`), bearer tokens, connection strings.
   - Replace matches with `[REDACTED_SECRET]`.

### 6.3 Intent Extraction via Local LLM

**Implementation: `backend/app/core/intent_extractor.py`**

The local LLM converts a sanitized diff into a structured intent summary.

**Prompt Template:**
```text
You are a code change analyzer. Given a git diff, output a JSON object describing what this commit does.

Rules:
- Focus on WHAT functionality changed, not HOW it was coded
- Do NOT include any source code snippets in your output
- Be specific about the domain (auth, database, UI, API, etc.)

Commit message: {raw_commit_message}
Branch: {branch}

Diff:
{sanitized_diff}

Respond with ONLY this JSON (no markdown, no explanation):
{"primary_intent": "1-2 sentence summary", "technical_tags": ["tag1", "tag2"], "scope": "BACKEND|FRONTEND|DEVOPS|DATABASE|FULLSTACK", "progress_indicator": "NEW_FEATURE|REFACTOR|BUG_FIX|PARTIAL_PROGRESS|TESTING"}
```

**Error Handling:**
- If Ollama returns malformed JSON: retry once with a stricter prompt appending `"Respond with valid JSON only. No extra text."`.
- If retry fails: fall back to a rule-based heuristic that extracts intent from the commit message + file paths changed (degraded but functional).
- If Ollama is unreachable: queue the commit in a `pending_analysis` table and retry when the service is detected alive.

### 6.4 Two-Stage Semantic Reconciliation Algorithm

**Implementation: `backend/app/core/reconciler.py`**

```
                      Raw Intent Summary
                              │
                              ▼
        ┌───────────────────────────────────────────┐
        │ Stage 1: Embedding Pre-Filter             │
        │ • Embed intent summary via Ollama         │
        │ • Cosine similarity vs all Active Tasks   │
        │ • Author affinity: +0.10 boost for tasks  │
        │   assigned to the commit's author         │
        │ • Output: top_k=3 with score > 0.45       │
        └─────────────────────┬─────────────────────┘
                              │
                    Top 3 Candidate Tasks
                              │
                              ▼
        ┌───────────────────────────────────────────┐
        │ Stage 2: LLM Cross-Verification           │
        │ • Prompt LLM with intent + each candidate │
        │ • Outputs: recommended_status, confidence,│
        │   and audit_reasoning per candidate        │
        └─────────────────────┬─────────────────────┘
                              │
                     Confidence Evaluation
            ┌─────────────────┼─────────────────┐
            │                 │                 │
            ▼                 ▼                 ▼
       Score >= 0.85     0.60 <= Score < 0.85   Score < 0.60
      [AUTO-TRANSITION]  [FLAGGED FOR HITL]     [NO ACTION]
    Task -> IN_PROGRESS    Create pending PM    Log commit as
       or DONE with        review entry with    unmatched in
        audit trace        suggested action     commit history
```

**Author Affinity Boost:** When a commit is authored by `david@team.com` and a candidate task is assigned to the user whose `git_usernames` includes `david@team.com`, the similarity score receives a configurable boost (`author_affinity_boost`, default: +0.10). This prevents cross-developer false matches.

**Stage 2 Verification Prompt:**
```text
Compare this code change against the candidate task.

Code Change:
{primary_intent}
Tags: {technical_tags}

Task:
- Title: {task_title}
- Description: {task_description}
- Acceptance Criteria: {acceptance_criteria}
- Current Status: {current_status}

Does this commit contribute to or complete this task?

Respond with ONLY this JSON:
{"match": true|false, "recommended_status": "DONE|IN_PROGRESS|NO_CHANGE", "confidence": 0.00-1.00, "reasoning": "one sentence explanation"}
```

### 6.5 State Transition Rules & Safeguards
- **Reversibility:** Every autonomous action creates an audit record with `previous_status` and `new_status`. The PM can "Undo" from the UI.
- **No False Completions:** Auto-transition to `DONE` requires confidence ≥ 0.85 AND the LLM explicitly recommending `DONE`. Otherwise, max auto-transition is to `IN_PROGRESS`.
- **Idempotency:** Processing the same commit SHA twice is a no-op (checked via `commits.sha` primary key).
- **Branch Awareness:** Only commits on the repository's tracked branches (configured per repo) trigger reconciliation.

---

## 7. REST API Specification

### 7.1 Repository Management
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/repositories` | Register a local Git repo path |
| `GET` | `/api/v1/repositories` | List all registered repos |
| `GET` | `/api/v1/repositories/{repo_id}` | Get repo details + stats |
| `DELETE` | `/api/v1/repositories/{repo_id}` | Unregister a repo |
| `POST` | `/api/v1/repositories/{repo_id}/init-hook` | Install post-commit hook in the target repo |
| `POST` | `/api/v1/repositories/{repo_id}/scan` | Manually scan for unprocessed commits |

### 7.2 Team / User Management
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/users` | Create a team member |
| `GET` | `/api/v1/users` | List all team members |
| `PUT` | `/api/v1/users/{user_id}` | Update user (name, role, git usernames) |
| `DELETE` | `/api/v1/users/{user_id}` | Remove a team member |

### 7.3 Task Management
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/tasks` | Create a task |
| `GET` | `/api/v1/tasks` | List tasks (filterable by `?status=`, `?assigned_to=`, `?repo_id=`) |
| `GET` | `/api/v1/tasks/{task_id}` | Get task detail including linked commits & audit trail |
| `PUT` | `/api/v1/tasks/{task_id}` | Update task fields |
| `PATCH` | `/api/v1/tasks/{task_id}/status` | Manually change task status (PM override) |
| `DELETE` | `/api/v1/tasks/{task_id}` | Delete a task |
| `POST` | `/api/v1/tasks/bulk` | Create multiple tasks at once |

### 7.4 Commit & Reconciliation
| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/hooks/commit` | Webhook receiver for Git hook (commit interception) |
| `GET` | `/api/v1/commits` | List processed commits (filterable by `?repo_id=`, `?author=`) |
| `GET` | `/api/v1/commits/{sha}` | Get commit detail: diff summary, tags, matched task |
| `GET` | `/api/v1/reconciliations` | List all reconciliation events |
| `GET` | `/api/v1/reconciliations/pending` | List flagged-for-review matches (HITL queue) |
| `POST` | `/api/v1/reconciliations/{id}/approve` | PM approves a flagged match |
| `POST` | `/api/v1/reconciliations/{id}/reject` | PM rejects a flagged match |
| `POST` | `/api/v1/reconciliations/{id}/override` | PM overrides with a different task |

### 7.5 Live Events
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/v1/events/stream` | SSE endpoint — pushes `task_updated`, `commit_processed`, `review_needed` events |

### 7.6 System
| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/v1/health` | Health check (Ollama status, DB status) |
| `GET` | `/api/v1/settings` | Get current runtime settings |
| `PUT` | `/api/v1/settings` | Update settings (model, thresholds) |

---

## 8. Database Schema Design (SQLite)

```sql
-- ============================================================
-- WIPIT Database Schema v2.0
-- Engine: SQLite 3 with WAL mode
-- ============================================================

PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

-- Repositories registered in WIPIT
CREATE TABLE repositories (
    id TEXT PRIMARY KEY,                -- UUID
    name TEXT NOT NULL,
    local_path TEXT NOT NULL UNIQUE,
    default_branch TEXT DEFAULT 'main',
    last_processed_sha TEXT,            -- Last commit SHA that was analyzed
    is_active BOOLEAN DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Team Members
CREATE TABLE users (
    id TEXT PRIMARY KEY,                -- UUID
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    role TEXT CHECK(role IN ('PM', 'FRONTEND', 'BACKEND', 'FULLSTACK', 'DEVOPS')) NOT NULL,
    git_usernames TEXT NOT NULL DEFAULT '[]',  -- JSON array: ["david@team.com", "David K"]
    is_active BOOLEAN DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Tasks / User Stories
CREATE TABLE tasks (
    id TEXT PRIMARY KEY,                -- UUID
    repo_id TEXT NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    description TEXT,
    acceptance_criteria TEXT DEFAULT '[]', -- JSON array of requirement strings
    status TEXT CHECK(status IN ('BACKLOG', 'TO_DO', 'IN_PROGRESS', 'IN_REVIEW', 'DONE')) DEFAULT 'TO_DO',
    assigned_to TEXT REFERENCES users(id) ON DELETE SET NULL,
    priority TEXT CHECK(priority IN ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL')) DEFAULT 'MEDIUM',
    sort_order INTEGER DEFAULT 0,       -- Position within column for drag-and-drop
    embedding BLOB,                     -- Serialized float32 vector (NumPy .tobytes())
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Processed Git Commits
CREATE TABLE commits (
    sha TEXT PRIMARY KEY,
    repo_id TEXT NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    author_name TEXT NOT NULL,
    author_email TEXT NOT NULL,
    message TEXT NOT NULL,
    branch TEXT NOT NULL,
    committed_at TIMESTAMP NOT NULL,    -- Original commit timestamp from Git
    diff_summary TEXT,                  -- LLM-generated plain English intent (nullable until processed)
    technical_tags TEXT DEFAULT '[]',   -- JSON array
    scope TEXT,                         -- BACKEND | FRONTEND | etc.
    progress_indicator TEXT,            -- NEW_FEATURE | BUG_FIX | etc.
    processing_status TEXT CHECK(processing_status IN ('PENDING', 'PROCESSED', 'FAILED')) DEFAULT 'PENDING',
    error_message TEXT,                 -- Populated on processing failure
    processed_at TIMESTAMP
);

-- Task-Commit Reconciliation & Audit Trail
CREATE TABLE reconciliations (
    id TEXT PRIMARY KEY,                -- UUID
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    commit_sha TEXT NOT NULL REFERENCES commits(sha) ON DELETE CASCADE,
    previous_status TEXT NOT NULL,
    new_status TEXT NOT NULL,
    confidence_score REAL NOT NULL,
    reasoning TEXT NOT NULL,            -- LLM's explanation
    is_auto_applied BOOLEAN DEFAULT 0,  -- 1 if auto-transitioned (confidence >= threshold)
    is_approved BOOLEAN,                -- NULL = pending, 1 = approved, 0 = rejected
    reviewed_by TEXT REFERENCES users(id) ON DELETE SET NULL,
    review_comment TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    reviewed_at TIMESTAMP,
    UNIQUE(task_id, commit_sha)         -- Prevent duplicate reconciliation for same task+commit
);

-- Indexes for common queries
CREATE INDEX idx_tasks_repo_status ON tasks(repo_id, status);
CREATE INDEX idx_tasks_assigned ON tasks(assigned_to);
CREATE INDEX idx_commits_repo ON commits(repo_id);
CREATE INDEX idx_commits_author ON commits(author_email);
CREATE INDEX idx_commits_processing ON commits(processing_status);
CREATE INDEX idx_reconciliations_pending ON reconciliations(is_approved) WHERE is_approved IS NULL;
```

---

## 9. Error Handling & Fallback Protocols

| Scenario | Detection | Fallback Behavior |
|---|---|---|
| **Ollama not running** | HTTP connection refused to `localhost:11434` | Queue commit as `PENDING`. Show warning in UI. Retry every 60s. Process backlog when Ollama comes online. |
| **LLM returns invalid JSON** | JSON parse error on response | Retry once with stricter prompt. If still fails, extract intent from commit message + file paths using rule-based heuristics. |
| **LLM times out** | Request exceeds `request_timeout_seconds` | Mark commit as `FAILED` with error message. Retry on next daemon cycle. |
| **Diff is empty** | Zero lines after sanitization | Skip reconciliation. Log commit as "no analyzable changes" (documentation-only, config-only, etc.). |
| **Git CLI not found** | `subprocess` FileNotFoundError | Fatal error at startup with clear message: "Git is required. Install from https://git-scm.com" |
| **Repository path invalid** | Path doesn't exist or has no `.git` | Return 400 error on registration. Periodic health check marks repo as inactive if path disappears. |
| **Embedding dimension mismatch** | Vector length mismatch during cosine similarity | Re-embed all tasks (triggered automatically when embedding model changes in config). |
| **All candidates below 0.45** | No viable match in Stage 1 | Skip Stage 2 entirely. Log commit as "unmatched" — visible in the UI commit history. |

---

## 10. Real-World Repository Testing & Evaluation

### 10.1 Evaluation Strategy
**Phase 1 (during development):** Use curated test scenarios with known-correct task-to-commit mappings. This gives deterministic pass/fail for unit and integration tests.

**Phase 2 (during hardening, Milestone 4):** Run against real open-source repositories (e.g., FastAPI, Express.js, a team member's personal project) with manually labeled ground-truth task mappings.

### 10.2 Commit Noise Patterns to Test
- Vague messages: `"fix"`, `"update"`, `"wip"`, `"done"`, `"."`, `"asdf"`.
- Multi-task commits: One commit touching both API auth and database migrations.
- Non-code commits: Only README changes, only `.gitignore`, only dependency bumps.
- Partial refactors: Renaming functions without changing behavior.
- Merge commits: Standard merges, squash merges, fast-forwards.
- Empty or trivially small diffs: Whitespace-only changes, single-line fixes.

### 10.3 Quantitative Success Metrics
- **Match Precision:** >88% of auto-transitions are correct.
- **Match Recall:** >80% of task-completing commits are correctly identified.
- **False-Positive Done Rate:** <3% of commits wrongly trigger `DONE`.
- **Inference Latency (8GB CPU laptop):** <10 seconds end-to-end per commit (diff extraction through board update).
- **Memory Usage:** Total WIPIT process (backend + Ollama) stays under 4GB on an 8GB system.

---

## 11. Step-by-Step Implementation Roadmap

```
  M1a: Git + Diff + LLM ──▶ M1b: Embeddings + Reconciler ──▶ M2: Persistence + Daemon
         (Week 1)                    (Week 2)                      (Weeks 3-4)
                                                                       │
                                                                       ▼
  M5: Packaging + Polish ◀── M4: Hardening + Eval ◀── M3: Kanban UI + Live Sync
      (Weeks 9-10)               (Weeks 7-8)               (Weeks 5-6)
```

### Milestone 1a: Git Operations + Diff Sanitization + LLM Intent (Week 1)
- [ ] Set up Python project (`pyproject.toml`, virtual environment, linting).
- [ ] Install and verify Ollama with `qwen2.5-coder:1.5b` on the laptop (confirm RAM usage).
- [ ] Implement `git_ops.py`: `get_commit_diff()`, `get_commit_metadata()`, `list_new_commits()`.
- [ ] Implement `diff_sanitizer.py`: file filtering, size capping, secret redaction.
- [ ] Implement `llm_client.py`: Ollama HTTP wrapper with timeout, retry, and JSON validation.
- [ ] Implement `intent_extractor.py`: Prompt template + structured JSON output.
- [ ] Write unit tests for each module.
- **Deliverable:** Run `python -m app.core.intent_extractor <repo_path> <commit_sha>` and see a clean JSON intent summary.

### Milestone 1b: Embedding Generation + Reconciliation Engine (Week 2)
- [ ] Install and verify `nomic-embed-text` in Ollama (confirm total RAM with both models).
- [ ] Implement `embeddings.py`: `embed_text()`, `cosine_similarity()`, `find_top_k_tasks()`.
- [ ] Implement `reconciler.py`: Two-stage algorithm (embed pre-filter → LLM verification).
- [ ] Implement author-affinity boost logic.
- [ ] Implement confidence threshold routing (auto/flag/ignore).
- [ ] Write integration tests with mock tasks and commits.
- **Deliverable:** CLI tool `python -m wipit.cli analyze <repo_path> <commit_sha>` outputs matched task, confidence, and reasoning.

### Milestone 2: SQLite Persistence + Git Interception Daemon (Weeks 3–4)
- [ ] Create SQLAlchemy models matching the schema in §8.
- [ ] Set up Alembic migrations.
- [ ] Implement FastAPI app skeleton with health check endpoint.
- [ ] Implement all CRUD API endpoints (§7.1–7.4).
- [ ] Implement `git_observer.py`: background polling daemon using `asyncio` task.
- [ ] Build Git hook installer: `POST /api/v1/repositories/{repo_id}/init-hook`.
- [ ] Implement commit processing pipeline: intercept → sanitize → extract → reconcile → persist.
- [ ] Implement SSE event stream (`/api/v1/events/stream`).
- **Deliverable:** Running `uvicorn` server where committing to a watched repo automatically creates reconciliation records visible via API.

### Milestone 3: Kanban Board UI + Real-Time Sync (Weeks 5–6)
- [ ] Scaffold Vite + React + TypeScript + Tailwind + shadcn/ui project.
- [ ] Build KanbanBoard with drag-and-drop columns (Backlog, To Do, In Progress, In Review, Done).
- [ ] Build TaskCard component showing title, assignee, priority badge, linked commit count.
- [ ] Build TaskDrawer (slide-out panel): full task detail, acceptance criteria, linked commits, AI audit trail with confidence scores and reasoning.
- [ ] Build ReviewQueue page: list of flagged reconciliations awaiting PM approval/rejection.
- [ ] Implement SSE hook (`useSSE.ts`) for live board updates without page refresh.
- [ ] Implement Repository and User management pages.
- [ ] Configure FastAPI to serve the built frontend as static files.
- **Deliverable:** Complete interactive web UI at `http://localhost:8765` with live updates.

### Milestone 4: Real-World Hardening + Multi-Developer Evaluation (Weeks 7–8)
- [ ] Create evaluation harness with labeled test dataset (§10).
- [ ] Test against real multi-author open-source repositories.
- [ ] Tune confidence thresholds based on precision/recall measurements.
- [ ] Handle edge cases: merge commits, squash merges, initial commits, empty diffs.
- [ ] Profile and optimize memory usage on 8GB laptop.
- [ ] Stress test: process 100+ commits in sequence, verify no memory leaks or DB corruption.
- **Deliverable:** Benchmark report with precision, recall, latency, and memory metrics.

### Milestone 5: Production Packaging + Polish (Weeks 9–10)
- [ ] Create single `start.py` or `wipit` CLI entry point that launches backend + serves frontend.
- [ ] Write comprehensive README with screenshots and quick-start guide.
- [ ] Create setup script / installer for one-command onboarding.
- [ ] Prepare live demo walkthrough (Sarah/Ali/David scenario).
- [ ] Write privacy whitepaper: "How WIPIT Guarantees Your Code Never Leaves Your Machine."
- [ ] (Stretch) Package as desktop app using Tauri or PyInstaller.
- **Deliverable:** Turnkey product ready for course evaluation and initial public release.

---

## 12. Prerequisites & Development Setup

### Required Software
1. **Python 3.11+** — [python.org](https://www.python.org/downloads/)
2. **Node.js 20 LTS+** — [nodejs.org](https://nodejs.org/)
3. **Git 2.40+** — [git-scm.com](https://git-scm.com/)
4. **Ollama** — [ollama.com](https://ollama.com/) (handles all local LLM and embedding inference)

### First-Time Setup Commands
```bash
# 1. Install Ollama models (one-time download)
ollama pull qwen2.5-coder:1.5b    # ~1.0 GB download, ~1.5 GB RAM at runtime
ollama pull nomic-embed-text       # ~274 MB download, shared Ollama process

# 2. Backend setup
cd backend
python -m venv .venv
.venv\Scripts\activate             # Windows
pip install -r requirements.txt

# 3. Frontend setup
cd frontend
npm install

# 4. Verify everything works
ollama list                        # Should show both models
python -c "import fastapi; print('FastAPI OK')"
npm run dev                        # Should start Vite dev server
```

### Estimated RAM Budget (8GB System)
| Process | RAM Usage |
|---|---|
| Windows OS + background | ~2.5 GB |
| Ollama (1.5B model loaded) | ~1.5 GB |
| Ollama (embedding model, shared) | ~0.3 GB |
| WIPIT Backend (Python/FastAPI) | ~0.2 GB |
| WIPIT Frontend (Vite dev server) | ~0.3 GB |
| Browser (1 tab) | ~0.5 GB |
| **Total** | **~5.3 GB** |
| **Remaining headroom** | **~2.7 GB** |

---

## 13. Verification & Safety Protocols

1. **Air-Gap Guarantee:** The backend makes HTTP calls ONLY to `localhost:11434` (Ollama). An automated test verifies no other outbound connections are attempted by monkey-patching `socket.create_connection`.
2. **Zero Code Persistence:** WIPIT stores plain-English intent summaries and metadata. Raw diffs are processed in-memory and never written to the database.
3. **Idempotent Processing:** The `commits.sha` primary key and `reconciliations(task_id, commit_sha)` unique constraint prevent duplicate processing.
4. **Graceful Degradation:** If Ollama is down, WIPIT continues serving the board UI and API. Commit analysis queues up and processes when Ollama recovers.

---

## 14. Future Modules (Post-Core, Not in Current Scope)

These are explicitly **deferred** and should not be worked on until the reconciliation engine is proven:

| Module | Description | Prerequisite |
|---|---|---|
| **PRD Ingestion** | Upload PDF → AI generates tasks automatically | Core engine working + UI complete |
| **Role-Based Auto-Assignment** | AI assigns tasks based on developer skills/history | User management + commit history data |
| **Dependency Detection** | Flag blocked tasks when upstream tasks are incomplete | Task relationship schema extension |
| **Multi-Repo Dashboard** | Single board spanning multiple repositories | Single-repo flow fully stable |
| **Webhook Support** | GitHub/GitLab/Gitea webhook receiver (complement to local hooks) | Core Git observer stable |
| **Team Notifications** | Email/Slack/Discord alerts for PMs | External service integration |
