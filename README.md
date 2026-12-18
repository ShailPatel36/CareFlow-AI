# CareFlow AI

**A supervisor-led multi-agent platform for coordinating home care and adult day care operations.**
Families ask for a change in plain language ("Dad won't come to day care tomorrow, cancel his ride and lunch"). Specialist AI agents check attendance, transport and meals in parallel, a verifier and deterministic business rules review the plan, a human approves it, and the backend executes and reports the *actual* outcome of every step.

> ⚠️ **Portfolio prototype.** Every person, schedule and notification is synthetic. CareFlow AI gives no clinical advice, sends no real messages and must not be used with real patient data.

## Status

**Phase 1 (Foundation) is complete and tested.** The multi-agent system starts in Phase 2. See [docs/PROGRESS.md](docs/PROGRESS.md) for exactly what works today, test results and known limitations.

| Works today | Coming next |
| --- | --- |
| FastAPI backend, full PostgreSQL schema (28 tables) with Alembic | LangGraph supervisor + attendance/transport/meal agents (Phase 2) |
| Login/logout/profile, JWT in HttpOnly cookie, role-based access | Human approval, rules engine, idempotent execution (Phase 3) |
| Resident list, profile and schedule APIs scoped per role, with audited denials | Caregiver, activities, notification and verifier agents (Phase 4) |
| Deterministic synthetic seed data (12 residents, 20 users, 2 weeks of schedules) | Chat, orchestration studio, approval center (Phase 5) |
| Next.js app shell, login, residents, profile settings, light/dark mode | Observability, CI hardening (Phase 6) |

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
uvicorn app.main:app --reload --port 8000
pytest                                          # 44 tests, needs the db container

cd ../frontend
npm install
npm run dev                                     # http://localhost:3000
```

Host port **5434** is used for Postgres so it doesn't clash with a locally installed PostgreSQL on 5432/5433.

## Environment variables

See [.env.example](.env.example). Nothing secret is committed; the default LLM provider is a free, deterministic `mock` so the project runs without paid API keys.

## Tech stack

Next.js 16 · React 19 · TypeScript · Tailwind CSS 4 · TanStack Query · FastAPI · Pydantic v2 · SQLAlchemy 2.1 (async) · Alembic · PostgreSQL 16 · LangGraph (Phase 2) · Docker Compose · GitHub Actions

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): system design, schema, agent workflow, security, ADRs
- [docs/IMPLEMENTATION_PLAN.md](docs/IMPLEMENTATION_PLAN.md): phases, dependencies, exit criteria, test matrix
- [docs/PROGRESS.md](docs/PROGRESS.md): checklist, test results, known limitations
- [CLAUDE.md](CLAUDE.md): conventions for AI-assisted development in this repo

## License

[MIT](LICENSE)
