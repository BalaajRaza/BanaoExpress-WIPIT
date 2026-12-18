# WIPIT — Initial Thoughts & Strategic Direction

## 1. Understanding the Core Idea

WIPIT's pitch is clear: **developers code, WIPIT tracks.** The system watches Git activity, semantically understands what changed, and autonomously updates a project board — no manual ticket-dragging. The PM gets a board that reflects *reality* rather than what people remembered to update.

That's a genuinely compelling premise. But the industry feedback you received is sharp and worth taking very seriously. Let me unpack each piece and then propose a focused path forward.

---

## 2. Addressing the Feedback Head-On

### 2.1 Differentiation — "Linear + MCP already does this"

This is partially true. Here's what already exists in the market:

| Capability | Linear + MCP | GitHub Projects | Jira + Automation | WIPIT (proposed) |
|---|---|---|---|---|
| Kanban board | ✅ | ✅ | ✅ | ✅ |
| Auto-link commits to issues | ✅ (via branch names) | ✅ (via `#issue` refs) | ✅ (via smart commits) | ✅ |
| AI task generation from PRD | ❌ | ❌ | ❌ (partial with Atlassian AI) | ✅ |
| **Semantic diff understanding** | ❌ | ❌ | ❌ | ✅ |
| **Auto-move tasks without developer action** | ❌ | Partial (PR-merge → done) | Partial (transition rules) | ✅ |
| **Works fully offline / on-prem** | ❌ | ❌ | ❌ (self-hosted Jira is dying) | ✅ |
| **Zero code leaves the machine** | ❌ | ❌ | ❌ | ✅ |

The existing tools require the developer to **explicitly signal** intent — by naming a branch `feat/AUTH-123`, or writing `fixes #42` in a commit message. If a developer doesn't do this, the link breaks. WIPIT's claim is that it **infers intent from the code diff itself**, even if the commit message is garbage like `"fix stuff"`.

**That inference — semantic reconciliation without developer cooperation — is the differentiator.** But only if it actually works reliably. That's where the engineering challenge lives.

### 2.2 Scope — "Don't boil the ocean"

The four-phase architecture you described covers: PRD ingestion → AI planning → Git observation → semantic reconciliation → board update → alerting. That's a lot. The feedback to narrow scope is correct.

**My recommendation: Phase 3 is the product. Everything else is scaffolding.**

The semantic reconciliation engine — the thing that reads a raw git diff, understands what it means in plain English, and matches it to a task — is the novel, defensible piece. PRD ingestion and Kanban boards are solved problems. Build just enough of the other phases to demonstrate Phase 3, but invest your engineering depth there.

### 2.3 Git-Native — "Learn Git, not GitHub"

This is excellent advice. If WIPIT only works with GitHub webhooks, it's a GitHub integration. If it works with **any Git repository** — including a bare repo on a network drive, a self-hosted Gitea instance, or a developer's local machine — it becomes infrastructure-agnostic.

Practically, this means:

- **Primary mechanism**: A local daemon or Git hook (post-commit, post-push) that watches for new commits. No cloud webhook needed.
- **Secondary mechanism**: Optional webhook support for GitHub/GitLab/Gitea for teams that prefer it.
- The system should read Git objects directly (`git log`, `git diff`, `git show`) — not rely on any hosting platform's API.

### 2.4 Privacy — "This is the big one"

The industry professionals essentially told you: **privacy is your moat.** Every other AI-powered PM tool sends code diffs through OpenAI or Anthropic APIs. Many companies — especially in defense, finance, healthcare, and government contracting — will never allow that.

If WIPIT runs **100% locally** with **local LLMs** and **zero network calls**, you have something no competitor offers. This isn't just a feature. This is the entire positioning:

> *"WIPIT: The only AI project tracker where your code never leaves your machine."*

---

## 3. The Refined Product Vision

Strip away the nice-to-haves. Here's the focused product:

### What WIPIT Actually Is (v1)

**A local-first, privacy-preserving engine that watches Git commits, semantically understands what changed, and maps those changes to project tasks — without the developer ever touching a ticket.**

### What It Is NOT (v1)

- Not a full PM suite (no Gantt charts, no resource planning, no sprint velocity)
- Not a PRD parser (that's a nice demo, but not the core engine)
- Not a CI/CD pipeline monitor
- Not dependent on any cloud API

### The Core Loop (Simplified)

```
Developer commits code
        ↓
WIPIT daemon detects new commit (via Git hook or polling)
        ↓
Reads the raw diff + commit message
        ↓
Local LLM summarizes the intent (privacy-safe summary)
        ↓
Reconciliation engine matches summary → active tasks
        ↓
Task status updated automatically
        ↓
PM sees the board update with an audit trail
```

---

## 4. Architecture Discussion

### 4.1 Should You Use Lab Machines or Laptops?

**Use the lab machines for development and testing. Design the product to run on the laptops.**

Here's the reasoning:

- Your **target user** is a developer on a regular workstation. If WIPIT requires an RTX 4000, your addressable market shrinks dramatically.
- The **lab machines** (RTX 4000 Ada, 16-32 GB RAM) are excellent for: running larger models during development, benchmarking different LLMs, faster iteration.
- The **final product** should work with quantized models on CPU or modest hardware. If you can make it work on an 8GB RAM laptop with a core i5, you've proven it's deployable anywhere.

### 4.2 Local LLM Strategy

For the semantic diff summarization task, you don't need GPT-4 class models. You need a model that can:

1. Read a code diff (usually <2000 tokens)
2. Output a 1-2 sentence plain-English summary of intent
3. Run fast enough to not block the developer

Good candidates (as of late 2026, easily runnable locally):

| Model | Size | Quantization | RAM Needed | GPU Needed | Quality |
|---|---|---|---|---|---|
| Llama 3.1 8B | 8B | Q4_K_M | ~6 GB | Optional | Good |
| Mistral 7B v0.3 | 7B | Q4_K_M | ~5 GB | Optional | Good |
| CodeLlama 7B | 7B | Q4_K_M | ~5 GB | Optional | Best for code |
| Phi-3 Mini | 3.8B | Q4_K_M | ~3 GB | No | Adequate |
| Qwen2.5-Coder 7B | 7B | Q4_K_M | ~5 GB | Optional | Very good for code |

**Inference runtime**: Use [Ollama](https://ollama.com) or [llama.cpp](https://github.com/ggerganov/llama.cpp) for local inference. Ollama is simpler to set up; llama.cpp gives more control.

On the **lab machines with RTX 4000 Ada** (16 GB VRAM): You can run 13B+ models comfortably, or run 7B models with near-instant inference. This is your dev environment.

On the **laptops with 8GB RAM, no GPU**: You can run 3-4B quantized models on CPU with acceptable latency (a few seconds per diff). This is your target deployment.

### 4.3 Proposed Tech Stack

Here's a practical stack — opinionated, but justified:

| Component | Technology | Why |
|---|---|---|
| **Core backend** | Python (FastAPI or Flask) | Rich Git library ecosystem, LLM tooling, team likely knows it |
| **Git interaction** | `GitPython` or raw `subprocess` calls to `git` | Direct Git access, no platform dependency |
| **Local LLM inference** | Ollama (wraps llama.cpp) | Simple API, model management, cross-platform |
| **Semantic matching** | Sentence embeddings (e.g., `all-MiniLM-L6-v2` via `sentence-transformers`) | Fast, local, no API calls. Embed task descriptions and diff summaries, match by cosine similarity |
| **Task storage** | SQLite | Zero-config, file-based, local-first. Perfect for a tool that runs on one machine |
| **Frontend / Board UI** | Lightweight web UI (React or even plain HTML + HTMX) | Keep it simple. This is not the differentiator |
| **Git event detection** | Git hooks (`post-commit`) + optional polling daemon | Works with any Git repo, no webhook server needed |

### 4.4 Semantic Reconciliation — The Hard Part

This is where you need to be honest about the difficulty. The reconciliation engine has two sub-problems:

**Problem A: Diff → Summary (Easier)**

Given a diff like:
```diff
+ def validate_jwt(token: str) -> bool:
+     payload = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
+     return payload is not None
```

Produce: *"Added JWT token validation function to the backend authentication module."*

This is a straightforward summarization task. Local 7B models handle this well. You can even use few-shot prompting with examples tailored to the project.

**Problem B: Summary → Task Match (Harder)**

Given the summary above and a list of active tasks:
- "Implement API Authentication" (assigned to David, In Progress)
- "Build User Registration Form" (assigned to Ali, In Progress)
- "Set up Database Migrations" (assigned to David, To Do)

Determine that this commit matches "Implement API Authentication."

This requires **semantic similarity**, not keyword matching. Approaches:

1. **Embedding-based matching**: Embed both the summary and each task description into vector space. Use cosine similarity to find the best match. Set a confidence threshold — below it, flag for human review instead of auto-moving.

2. **LLM-based matching**: Ask the local LLM directly: *"Which of these tasks does this commit most likely address?"* More accurate but slower.

3. **Hybrid**: Use embeddings for fast pre-filtering, then LLM for confirmation on the top candidate.

**The confidence threshold is critical.** WIPIT should NOT auto-move a task if it's not confident. A wrong auto-move is worse than no auto-move. When uncertain, it should flag the commit for PM review with its best guess. This is what builds trust.

---

## 5. What Actually Sets WIPIT Apart — The Pitch

After absorbing the feedback, here's the honest positioning:

### WIPIT is NOT "another AI project management tool."

WIPIT is a **local-first, privacy-preserving Git observer** that:

1. **Never sends your code anywhere.** The entire pipeline — diff reading, summarization, task matching — runs on your machine with local models. Your code, your machine, period.

2. **Doesn't require developer discipline.** No special branch names, no magic commit message syntax, no PR templates. Write your commit message however you want. WIPIT understands the *code*, not the *message*.

3. **Works with any Git repo.** Not just GitHub. Not just GitLab. Any `.git` directory. Self-hosted, air-gapped, on a USB drive — doesn't matter.

4. **Explains its reasoning.** Every automated action comes with a trace: *"I moved this task because commit abc123 added JWT validation, which matches the requirement for API authentication with 94% confidence."* Full auditability.

### The One-Line Pitch

**"Git tracks your code. WIPIT tracks your progress. Nothing leaves your machine."**

---

## 6. Suggested Implementation Roadmap

### Milestone 1: Proof of Concept (2-3 weeks)
- [ ] Set up Ollama with a code-capable 7B model on a lab machine
- [ ] Write a Python script that takes a `git diff` output and produces a plain-English summary via local LLM
- [ ] Manually create 10-15 sample tasks in a JSON/SQLite file
- [ ] Implement embedding-based matching (summary → task)
- [ ] Measure accuracy: does it match the right task? Track precision/recall
- **Deliverable**: A CLI tool where you run `wipit analyze <commit-hash>` and it tells you which task the commit addresses

### Milestone 2: Automation Layer (2-3 weeks)
- [ ] Build a `post-commit` Git hook that triggers WIPIT automatically
- [ ] Add a simple SQLite-backed task board (task name, assignee, status)
- [ ] Implement auto-status-update with confidence thresholds
- [ ] Add audit trail logging (why was this task moved?)
- **Deliverable**: A working pipeline where committing code automatically updates task status

### Milestone 3: User Interface (2-3 weeks)
- [ ] Build a minimal Kanban board web UI
- [ ] Show task cards with status, assignee, and linked commits
- [ ] Display AI trace/reasoning for each status change
- [ ] Add manual override (PM can reject an AI decision)
- **Deliverable**: Sarah (PM) can see and interact with the board

### Milestone 4: PRD Ingestion (if time permits)
- [ ] PDF text extraction (PyMuPDF or pdfplumber)
- [ ] LLM-based task generation from extracted text
- [ ] Role-based assignment heuristics
- **Deliverable**: Upload a PDF, get a populated board

### Milestone 5: Polish and Demo
- [ ] Test on laptop hardware (8GB RAM, CPU-only)
- [ ] Performance benchmarking (latency per commit analysis)
- [ ] Prepare demo scenario with Sarah/Ali/David workflow
- [ ] Document the privacy architecture for the pitch

---

## 7. Open Questions for Discussion

These are the decisions I'd like to work through with you:

1. **Language/Framework**: I proposed Python + FastAPI above. Is the team comfortable with Python, or would you prefer something else (Node.js, Go, etc.)?

2. **Scope for your context**: Is this a semester project, a startup MVP, a research prototype, or a hackathon demo? The depth of engineering changes significantly based on this.

3. **Accuracy expectations**: Are you targeting "works well in a live demo" (curated scenarios) or "works reliably in production" (arbitrary repos)? The former is achievable in weeks; the latter is months of work.

4. **PRD ingestion priority**: The feedback suggested dropping it or deprioritizing it. Do you agree, or is it important for your use case?

5. **Multi-developer vs. single-developer**: Should v1 handle a real 3-person team (with task assignment, conflict detection, etc.), or is a single-developer demo sufficient?

6. **Lab vs. laptop deployment**: Are you okay developing on lab machines and then demonstrating on a laptop, or does it need to run entirely on the laptop from day one?

---

## 8. My Honest Take

The concept is strong. The privacy angle is **genuinely underserved** in the market and makes for a compelling differentiator. The semantic reconciliation idea is intellectually interesting and technically feasible with modern local LLMs.

The risk is scope. The four-phase vision is a product company's roadmap, not a single team's first build. My strongest advice: **build the reconciliation engine first, prove it works, and wrap everything else around it.** If the engine can't reliably match commits to tasks, no amount of Kanban UI or PRD parsing will matter. If it CAN reliably do that, you have something genuinely novel.

The hardware is more than sufficient. The RTX 4000 Ada machines are overkill for 7B models — which is good, it means fast iteration. And if you can make it work on the 8GB laptops too, you've proven the "runs anywhere" claim.

---

*Document created: November 3, 2026*
*Status: Awaiting team discussion*