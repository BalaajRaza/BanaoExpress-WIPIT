# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary:** the PM or tech lead of a small software team (roughly 3 to 15 developers). They own the spec, the plan and the board, and they are tired of chasing status updates.
- **Secondary:** the developers on that team. They mostly commit code and glance at My Tasks / My Progress; WIPit moves their cards for them.
- **Right now (December 2026):** hackathon judges watching a live demo of app.wipit.dev. They see the product for minutes, so the main flows must read at a glance.

## Product Purpose

WIPit turns a product requirements document (PRD) into verified requirements and a planned backlog, then watches Git commits to keep that backlog's board accurate, explaining every AI decision. Success: a team stops holding status meetings because the board already matches the code.

The moment the product must make memorable: **a spec turning into a plan.** A PM drops in a PRD and watches it become requirements quoted verbatim from the document, then phases, features, tasks with acceptance criteria, suggested owners and a timeline.

## Positioning

- Requirements carry the **verbatim quote** from the source document, checked against it (`VERIFIED`, `VERIFIED_FUZZY`, `UNVERIFIED`). Nothing is paraphrased into existence.
- The board is reconciled against **actual commits and diffs**, not self-reported status.
- **Every AI output is an inspectable decision** (the "Why?" panel): confidence, evidence (quotes or diff hunks), alternatives, engine/model and prompt version.
- **Trust levels:** Shadow (default: AI suggests, a person approves), Assisted, Autonomous. Rule-based fallback results are never applied automatically; every automated move is reversible.

## Operating Context

- Hosted at app.wipit.dev (Cloudflare Pages front end, Render API, Supabase Postgres, Gemini for AI); can also run locally with Ollama.
- Workflow: create a project (6-step onboarding: basics, repository, team roster, scope, automation, review & launch) → upload a PRD (`.md`, `.txt`, `.pdf`, `.docx` or pasted text) → review extracted requirements and open questions → generate features, tasks and a timeline → connect a GitHub repo → commits arrive → suggestions land in the Reviews inbox → the board moves.
- Used at a desk, on a laptop or large monitor, during focused planning sessions and quick daily check-ins.

## Capabilities and Constraints

- **Task statuses:** exactly three: To Do, In Review, Done. A suggestion moves a card to In Review only; Done needs approval (or Autonomous mode).
- **Roles (one list):** PM, Frontend, Backend, Fullstack, DevOps, QA, Design.
- **Access:** owners/PMs manage a project; plain members get read-only views of specific routes and their assigned tasks.
- **Routing:** hash URLs (`#/workspace/projects/<id>/<tab>?task=<id>`, `#/workspace/my-tasks`) must keep working, both ways.
- **Stack:** React 18, TypeScript, Vite, Tailwind CSS, lucide-react icons, GSAP available. Existing behaviour, API calls and state flow must keep working; this is a visual and UX redesign, not a rewrite of logic.
- AI jobs run in a background queue and stream progress over SSE; slow steps (extraction, decomposition) need honest progress states.

## Brand Commitments

- Name: **WIPit** (wordmark with a violet full stop), logo `public/WIPIT_logo.png`. Keep both.
- **Violet is the brand colour.** Keep it.
- Voice: plain, direct, specific; no hype. Errors say what went wrong and how to fix it.

## Evidence on Hand

- Real product content: `docs/sample_prd.md` (a sample PRD), benchmark report in `docs/milestone4_benchmark_report.md`.
- Earlier design references in `designs_refs/` (home page, landing, onboarding, PRD upload).
- No customer logos, testimonials or usage numbers exist; don't invent any.

## Product Principles

1. **Show the evidence.** Every AI claim sits next to its source: the quote, the diff, the confidence.
2. **People decide, AI suggests.** Approval is one obvious click; nothing irreversible happens silently.
3. **The board should match the code.** Status comes from commits, not from chasing people.
4. **Calm under load.** Long AI steps show honest progress, never a frozen screen.

## Accessibility & Inclusion

WCAG 2.1 AA contrast, full keyboard use, visible focus, and `prefers-reduced-motion` respected (already wired in `index.css`).
