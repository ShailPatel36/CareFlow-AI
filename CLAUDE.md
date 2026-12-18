# CLAUDE.md

Guidance for Claude Code working in this repository.

## What this is

CareFlow AI: a **portfolio prototype** of a supervisor-led multi-agent platform (LangGraph + FastAPI + PostgreSQL + Next.js) for a **fictional** home care / adult day care agency. Synthetic data only. No real patients, notifications, clinical advice, or emergency automation.

This is an **independent project**. It does not depend on, import from, or modify `snd-homecare` (the separate agentic chatbot project).

Key docs: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (design + schema + ADRs), [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md) (phases + exit criteria), [docs/PROGRESS.md](docs/PROGRESS.md) (status, test results, limitations). Update PROGRESS.md at the end of every work session.

## Non-negotiable rules

1. **Agents propose, the backend executes.** LLM agents only call read tools and produce typed `ProposedAction`s. All writes go through `services/` after approval, re-checking permissions and business rules at execution time.
2. **Never claim success that didn't happen.** User-facing outcomes are rendered from recorded execution results, never from the plan.
3. **Authorize every request server-side.** Resident-scoped reads/writes go through `security.policies.can_access_resident`. Unlinked residents return 404 and the denial is audited.
4. **Synthetic data only.** No real names/addresses/phones, no hardcoded secrets. Seed data lives in `backend/app/database/seed.py`.
5. **No paid API calls by default.** `LLM_PROVIDER=mock` is the default and the only provider used in tests/CI. Mock outputs are labeled simulated. The real provider is Gemini (`LLM_PROVIDER=gemini` + `GOOGLE_API_KEY`); never call it from tests.
6. **Do not mark features complete without tests.** PROGRESS.md lists only tested features as done.
7. **No deploys, real notifications, paid API usage or git push without the user's explicit go-ahead.** Committing on `main` at the end of each tested phase is approved.
8. **Agents propose through `prepare_*` tools only.** Graph state stays plain JSON; live objects go in `WorkflowDeps` (LangGraph `context`). Safety/handoff texts are templates in `app/agents/i18n.py`, never model output.

## Layout

```
backend/app/
  api/            FastAPI routers (thin), deps.py
  security/       passwords, jwt, current user, RBAC policies
  services/       use cases; own transactions; only place that mutates
  repositories/   query helpers, no auth decisions
  models/         SQLAlchemy 2.0 models (= schema)
  schemas/        Pydantic v2 I/O models
  database/       engine/session, seed
  observability/  structlog config, request-id middleware
  core/           settings, errors, time helpers
  agents/         supervisor, specialist loop, llm call wrapper, safety screen, i18n, mock behaviours
  orchestration/  LangGraph graph, runner (background runs + checkpointer), store, deps
  tools/          tool registry (allow-lists, validation, re-authorization) + care tools
  providers/      LLMProvider protocol, mock, gemini, factory + cost estimates
  prompts/        versioned agent prompts (*.md) + loader
  rules/ memory/  (Phase 3+)
backend/migrations/   Alembic
backend/tests/        unit/ + integration/
frontend/             Next.js App Router (src/app, src/components, src/lib)
```

Dependency direction: `api → services → repositories → models`. `security` may be used by `api` and `services`. Nothing imports from `api`.

## Commands

All backend commands run from `backend/` with the venv active (`.venv\Scripts\activate` on Windows, `source .venv/bin/activate` elsewhere).

```bash
# infra
docker compose up -d db                          # Postgres 16 on localhost:5434

# backend
python -m venv .venv && pip install -e ".[dev]"
alembic upgrade head
python -m app.database.seed                      # idempotent synthetic data
python -m app.serve [--reload]                   # http://127.0.0.1:8000/docs (not plain uvicorn on Windows: psycopg needs a Selector loop)
pytest                                           # unit + integration (needs db)
ruff check . && ruff format --check . && mypy app

# frontend (from frontend/)
npm install
npm run dev                                      # http://localhost:3000
npm run lint && npm run build

# everything
docker compose up --build
```

## Coding conventions

- Python 3.12, full type hints, `ruff` (line length 100), `mypy --strict` on `app/`.
- SQLAlchemy 2.0 style: `Mapped[...]`, `mapped_column`, `select()`; async sessions only.
- Pydantic v2 for every boundary. No raw dicts crossing layers.
- Timestamps are `timestamptz` UTC; "today/tomorrow" is computed in `settings.agency_timezone` via `core.time`.
- Errors: raise `AppError` subclasses (`NotFoundError`, `ForbiddenError`, `ConflictError`, …); the handler returns `{"error": {"code", "message", "request_id"}}`.
- Logs: `structlog.get_logger()`; never log passwords, tokens, or full resident profiles.
- Business rule values that look like policy are stored as config and flagged `is_illustrative`.
- Frontend: TypeScript strict, server components by default, `"use client"` only where needed, shadcn/ui primitives, Tailwind tokens (no ad-hoc colours), every control must actually work or be visibly disabled/labelled "coming in Phase N".

## Testing standards

- Every API endpoint: happy path + auth failure + permission failure.
- Every business rule and DB constraint: a test that proves it rejects bad input.
- Integration tests use the `careflow_test` database (`TEST_DATABASE_URL`); each test runs in a rolled-back transaction.
- Agent tests run with the mock provider only.
- Report real test output in PROGRESS.md; never summarize a failing run as passing.
