# CareFlow AI

**A supervisor-led multi-agent platform for coordinating home care and adult day care operations.**
Families ask for a change in plain language ("Dad won't come to day care tomorrow, cancel his ride and lunch"). Specialist AI agents check attendance, transport and meals in parallel, a verifier and deterministic business rules review the plan, a human approves it, and the backend executes and reports the *actual* outcome of every step.

> ⚠️ **Portfolio prototype.** Every person, schedule and notification is synthetic. CareFlow AI gives no clinical advice, sends no real messages and must not be used with real patient data.

## Status

**Phases 1–2 are complete and tested (93 backend tests).** Ask the assistant in English, Gujarati or Hindi; the supervisor plans, specialist agents check real records in parallel, and you get an exact list of proposed changes. Approving and executing them is Phase 3. See [docs/PROGRESS.md](docs/PROGRESS.md) for what works, test results and known limitations.

| Works today | Coming next |
| --- | --- |
| LangGraph supervisor + attendance, transportation and meal agents; parallel waves; Postgres checkpoints; clarification; restart-safe | Human approval, rules engine, idempotent execution, partial-failure reconciliation (Phase 3) |
| Tool registry with per-agent allow-lists, validation and per-call authorization; agents can only *prepare* changes | Caregiver, activities, notification and verifier agents (Phase 4) |
| Safety screen (emergency → 911, clinical → coordinator) before any model call | Orchestration studio, approval center, dashboards (Phase 5) |
| Free deterministic mock model (default) and a Gemini adapter (`LLM_PROVIDER=gemini`) | Observability, CI hardening (Phase 6) |
| Chat with live agent activity over SSE; login, RBAC, residents, settings, light/dark | |

## Architecture in one picture

```
Next.js UI ──REST/SSE──► FastAPI ──► Supervisor agent (LangGraph)
                                        ├─ Attendance ─┐
                                        ├─ Transport  ─┼─ read-only checks, run in parallel
                                        ├─ Meals      ─┘
                                        ▼
                         Verifier + deterministic rules ─► Human approval ─► Executor
                                                                               │
                                        PostgreSQL (domain data, checkpoints, audit) ◄┘
```

The core rule: **agents propose, the backend executes.** LLMs never write to the database; every mutation is re-authorized and re-validated by deterministic code at execution time. Details and design decisions are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Quick start (Docker)

Requires Docker Desktop.

```bash
cp .env.example .env            # then set JWT_SECRET to a long random string
docker compose up --build
```

- App: http://localhost:3000
- API docs (Swagger): http://localhost:8000/docs

Sign in with any seeded account, e.g. `family.nisha@careflow.example.com` or `coord.meera@careflow.example.com`, using the `SEED_USER_PASSWORD` from your `.env`. The login page has quick-fill buttons for each role.

## Local development

```bash
docker compose up -d db                         # Postgres on localhost:5434

cd backend
python -m venv .venv && .venv/Scripts/activate  # source .venv/bin/activate on macOS/Linux
pip install -e ".[dev]"
alembic upgrade head
python -m app.database.seed
python -m app.serve                             # API on http://127.0.0.1:8000
pytest                                          # 93 tests, needs the db container

cd ../frontend
npm install
npm run dev                                     # http://localhost:3000
```

Host port **5434** is used for Postgres so it doesn't clash with a locally installed PostgreSQL on 5432/5433.

## Environment variables

See [.env.example](.env.example). Nothing secret is committed. The default LLM provider is a free, deterministic `mock` (outputs labelled *simulated*), so the project runs without any API key. To use a real model, set `LLM_PROVIDER=gemini` and `GOOGLE_API_KEY` (Gemini's free tier covers the default `gemini-3.8-flash`; synthetic request data is then sent to Google).

## Tech stack

Next.js 16 · React 19 · TypeScript · Tailwind CSS 4 · TanStack Query · FastAPI · Pydantic v2 · SQLAlchemy 2.1 (async) · Alembic · PostgreSQL 16 · LangGraph · Google Gemini (`google-genai`) · Server-Sent Events · Docker Compose · GitHub Actions

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): system design, schema, agent workflow, security, ADRs
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md): phases, dependencies, exit criteria, test matrix
- [docs/PROGRESS.md](docs/PROGRESS.md): checklist, test results, known limitations
- [CLAUDE.md](CLAUDE.md): conventions for AI-assisted development in this repo

## License

[MIT](LICENSE)
