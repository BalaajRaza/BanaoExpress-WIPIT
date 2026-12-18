# BanaoExpress-WIPIT

Baseline repository structure for modular migration of the WIPIT codebase.

## Directory Structure

```text
BanaoExpress-WIPIT/
├── .github/
│   └── workflows/
├── backend/
│   ├── alembic/
│   │   └── versions/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   │   ├── ai/
│   │   │   ├── ingestion/
│   │   │   ├── planning/
│   │   │   └── understanding/
│   │   ├── evaluation/
│   │   ├── models/
│   │   ├── schemas/
│   │   └── services/
│   ├── scripts/
│   └── tests/
│       └── test_api/
├── data/
├── docs/
│   └── benchmarks/
└── frontend/
    ├── public/
    │   └── landing/
    ├── scripts/
    │   └── hero-shots/
    └── src/
        ├── components/
        │   ├── Auth/
        │   ├── Board/
        │   ├── Common/
        │   ├── Explain/
        │   ├── HITL/
        │   ├── Landing/
        │   ├── Layout/
        │   ├── Navigation/
        │   ├── Onboarding/
        │   ├── Planning/
        │   ├── Project/
        │   ├── Requirements/
        │   ├── Site/
        │   ├── TaskDetail/
        │   ├── Team/
        │   └── Views/
        ├── hooks/
        ├── services/
        ├── types/
        └── utils/
```
