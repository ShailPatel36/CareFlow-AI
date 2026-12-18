# CareFlow AI: Implementation Plan

Source: *CareFlow AI – Complete Project Plan* (FR-01 … FR-15, scenarios 1–4). Design details live in [ARCHITECTURE.md](ARCHITECTURE.md); status lives in [PROGRESS.md](PROGRESS.md).

**Rule:** a phase is done only when its exit criteria pass as automated tests. Nothing is marked complete on the strength of code alone.

---

## 1. Dependencies

### Backend (Python 3.12)

| Package | Purpose | Phase |
| --- | --- | --- |
| fastapi, uvicorn[standard] | API server | 1 |
| pydantic ≥2, pydantic-settings | Schemas, config from env | 1 |
| sqlalchemy[asyncio] 2.1, asyncpg | ORM, async Postgres driver | 1 |
| tzdata | IANA timezones for zoneinfo on Windows / slim images | 1 |
| alembic | Migrations | 1 |
| pyjwt, argon2-cffi | JWT, password hashing | 1 |
| structlog | Structured JSON logs | 1 |
| pytest, pytest-asyncio, httpx | Tests, async test client | 1 |
| ruff, mypy | Lint, type check | 1 |
| langgraph, langgraph-checkpoint-postgres, psycopg[binary], psycopg-pool | Orchestration, durable Postgres checkpoints | 2 |
| sse-starlette | SSE responses | 2 |
| google-genai | Gemini provider (only called when `LLM_PROVIDER=gemini`) | 2 |
| tenacity | Retry with exponential backoff | 3 |
| opentelemetry-sdk, opentelemetry-instrumentation-fastapi, langsmith | Tracing | 6 |
| slowapi | Rate limiting | 6 |

### Frontend (Node 22)

| Package | Purpose | Phase |
| --- | --- | --- |
| next 16, react 19, typescript | App framework (16 chosen over 15, which bundles a vulnerable PostCSS) | 1 |
| tailwindcss, shadcn/ui (Radix), lucide-react | UI system | 1 |
| next-themes | Light/dark mode | 1 |
| @tanstack/react-query | Server state | 1 |
| next-intl | en / gu / hi UI strings | 5 (scaffold in 1) |
| @xyflow/react (React Flow) | Orchestration studio | 5 |
| recharts | Charts | 5 |
| zustand | Client state (chat stream) | 5 |
| vitest, @testing-library/react, @playwright/test | Unit + E2E | 5–6 |

### Infrastructure

PostgreSQL 16 (Docker image `postgres:16-alpine`, with `btree_gist` + `pgcrypto` extensions), Docker Compose, GitHub Actions. Redis is **not** needed until a separate worker is introduced.

---

## 2. Key design decisions to make early (and the chosen answers)

| Question | Decision |
| --- | --- |
| Can agents mutate data? | No. Agents produce `ProposedAction`s; the executor mutates after approval. |
| Where do business rules live? | `backend/app/rules/` as pure functions + DB constraints as last line of defence. |
| How is approval bound? | `(workflow_id, plan_version, plan_hash, user_id)`; hash recomputed at execution. |
| How is duplication prevented? | Idempotency key per action + domain partial unique indexes. |
| How is "tomorrow" resolved? | In the agency timezone (`AGENCY_TIMEZONE`, default `America/New_York`), never server-local. |
| How is the mock LLM made useful? | Deterministic intent parser + plan builder producing the same Pydantic schemas as real models; output labeled `provider=mock (simulated)`. |
| Where does a workflow run? | Background asyncio task in the API process; resumable from the Postgres checkpoint. |
| Language support? | UI strings via next-intl; agent replies in user's `preferred_language`; mock provider ships templates for en/gu/hi. |

## 3. Implementation challenges (and mitigations)

1. **LLM output reliability:** structured output + Pydantic validation + 2 bounded repair retries; fallback to clarification.
2. **Parallel fan-out with dependencies:** topological layering of `ExecutionPlan.tasks` by `depends_on`; each layer dispatched with `Send`; reducers merge per-task results by key.
3. **HITL across restarts:** `interrupt()` + `AsyncPostgresSaver`; approval API resumes with `Command(resume=…)`; stale versions rejected.
4. **Partial failure honesty:** final response rendered from `execution_results` only; tests assert wording for partial outcomes.
5. **Race conditions on capacity:** row locks + CHECK constraints; concurrency test with two simultaneous bookings for the last seat.
6. **Multilingual quality:** Gujarati/Hindi strings reviewed in fixtures; LLM asked to reply in user's language; mock uses templates.
7. **Cost control:** default provider is `mock`; real providers need an explicit env key and are never used in CI.
8. **Cross-user leakage:** every repository query for resident data goes through an authorized resident-ID set; tests for each role.

---

## 4. Phases

### Phase 1: Foundation ✅ complete (2026-12-17)

#### Scope

- Monorepo skeleton (`backend/`, `frontend/`, `docs/`, `scripts/`, `datasets/`), `.env.example`, `.gitignore`, MIT license, README, CLAUDE.md.
- FastAPI app factory, settings, structured logging, request IDs, error envelope, `/health` (liveness) and `/health/ready` (DB check).
- SQLAlchemy models for the **full** schema in ARCHITECTURE §4 + Alembic initial migration (extensions, enums, constraints).
- Auth: register-free seeded users, `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `PATCH /auth/me` (profile: name, language), cookie + bearer.
- RBAC: `require_roles`, `can_access_resident`, audit of denials.
- First resident-scoped read APIs (needed to prove RBAC): `GET /residents`, `GET /residents/{id}` (profile + meal prefs + family links), `GET /residents/{id}/schedule?from&to` (attendance, transport, meals, activities, caregiver assignments).
- Deterministic synthetic seed (`python -m app.database.seed`): users for every role, ~12 residents, caregivers, vehicles/runs, meals, activities for a rolling 14-day window.
- Docker Compose: `db`, `backend`, `frontend`.
- Frontend: Next.js + Tailwind + shadcn base, app shell (sidebar nav for all 9 pages), light/dark, login page, auth guard, Residents list wired to the API. Other pages are explicitly labelled placeholders.

#### Exit criteria (automated)

- Migrations apply on a clean DB and downgrade cleanly.
- Constraint tests: duplicate attendance per day rejected; second active ride booking rejected; activity over capacity rejected; overlapping caregiver assignment rejected.
- Auth tests: login ok/bad password/inactive user, `me`, logout clears cookie, expired/forged token → 401.
- RBAC tests: family sees only linked residents (list + detail → 404 for others, denial audited); coordinator/admin see all; caregiver sees assigned only.
- Seed is idempotent (run twice → same counts).
- `next build` succeeds; lint passes.

### Phase 2: Core multi-agent vertical slice (absence scenario) ✅ complete (2026-12-17)

Built with Gemini (`google-genai`) as the real provider adapter, per the owner's choice; Anthropic/OpenAI/Groq/Ollama adapters are not planned unless requested. Details and test results: [PROGRESS.md](PROGRESS.md).

- Provider abstraction (`LLMProvider` protocol) + `MockProvider` + one real provider adapter (Anthropic/OpenAI), selectable per agent.
- Versioned prompts in `prompt_versions`, seeded from `backend/app/prompts/*.md`.
- Pydantic schemas: `Intent`, `ExecutionPlan`, `PlanTask`, `ProposedAction`, `ToolResult`.
- Read tools + `prepare_*` tools for attendance, transportation, meals, with per-agent allow-lists.
- LangGraph graph: intake → plan → clarify → parallel checks → respond (no execution yet), checkpointed in Postgres.
- Conversations + messages API, `POST /conversations/{id}/messages` starts a workflow, SSE event stream.
- **Exit:** Scenario 1 produces a correct plan with parallel transport+meal checks; clarification for missing date/resident; unauthorized resident rejected; state survives process restart.

### Phase 3: Workflow reliability

- Rules engine (deadline, capacity, duplicates, diet/allergy, service area) with configurable values.
- Approval interrupt + approval center API (approve/reject/modify/escalate), plan hash binding.
- Deterministic executor with per-task transactions, idempotency keys, tenacity retries, reconciliation.
- Fault-injection hooks for tests (tool timeout, transport failure).
- **Exit:** Scenario 1 end-to-end with real DB changes; stale approval 409; duplicate confirmation no-op; tool timeout retried; Scenario 4 reported accurately; restart mid-approval resumes.

### Phase 4: Additional agents

- Caregiver matching (language, skills, availability, overlap), activities (capacity, transport coupling), notification agent (simulated, post-success only), LLM verifier node.
- **Exit:** Scenarios 2 and 3 end-to-end; caregiver conflict and event-capacity tests; notifications only for succeeded tasks.

### Phase 5: Advanced frontend

- Assistant (streaming chat, threads, search, suggested questions, approval cards, tool indicators, model picker), Orchestration Studio (React Flow live graph + inspector + timeline), Approval Center, Dashboard, Residents, Caregivers, Workflow History (resume), Monitoring, Settings (models, prompts, rules, language).
- next-intl en/gu/hi, accessibility pass (keyboard, contrast, large-text mode).
- **Exit:** Playwright E2E for absence flow incl. approval; axe accessibility checks on key pages.

### Phase 6: Production-minded engineering

- OpenTelemetry + optional LangSmith with redaction; metrics endpoints feeding Monitoring; rate limiting; security headers; prompt-injection test suite; GitHub Actions (lint, type, unit, integration with Postgres service, build, Playwright); Docker images hardened.
- **Exit:** CI green; injection suite passes; metrics distinguish unknown vs zero.

### Phase 7: Portfolio preparation

- README polish, architecture diagrams, ADR write-ups, demo script + video, interview notes. **GitHub publication only after explicit approval.**

---

## 5. Test strategy

| Level | Tooling | What |
| --- | --- | --- |
| Unit | pytest | Rules engine, plan hashing, topological layering, mock provider, schemas |
| Integration | pytest + real Postgres (Docker) | Repositories, constraints, services, API with auth, graph runs with mock provider |
| E2E | Playwright | Login → chat → approve → see results; role restrictions in UI |
| Safety | pytest | Prompt injection, out-of-scope handoff, cross-resident access |

Integration tests use a dedicated `careflow_test` database recreated per session; each test runs inside a transaction that is rolled back.

## 6. Core acceptance test matrix (from plan §14)

| Case | Phase |
| --- | --- |
| Successful absence workflow | 3 |
| Clarification of missing date / resident | 2 |
| Rejected or stale approval | 3 |
| Unauthorized resident access | 1 (API), 2 (agent) |
| Duplicate confirmation | 3 |
| Tool timeout | 3 |
| Partial transport failure | 3 |
| Restart and resume | 2–3 |
| Caregiver conflict | 1 (DB constraint), 4 (agent) |
| Event capacity exceeded | 1 (DB constraint), 4 (agent) |
| Safe out-of-scope request | 2 |
