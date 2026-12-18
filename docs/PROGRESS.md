# CareFlow AI: Progress

Last updated: **2026-12-17**, end of the Phase 1 session.

Legend: ✅ implemented **and** covered by passing automated tests · 🟡 implemented, verified manually only · ⬜ not started

## Phase status

| Phase | Status |
| --- | --- |
| 1. Foundation | ✅ Complete (exit criteria met, see below) |
| 2. Core multi-agent vertical slice | ⬜ Next |
| 3. Workflow reliability | ⬜ |
| 4. Additional agents | ⬜ |
| 5. Advanced frontend | ⬜ |
| 6. Production-minded engineering | ⬜ (CI workflow file exists; not yet run on GitHub) |
| 7. Portfolio preparation | ⬜ |

## Phase 1 checklist

### Backend
- ✅ FastAPI app factory, settings from env, JSON error envelope with `request_id`, `X-Request-ID` middleware, structured logs with secret redaction
- ✅ `/health` (liveness) and `/health/ready` (database check)
- ✅ Full schema: 28 tables, 15 PostgreSQL enums, FKs, indexes (incl. GIN + full-text), CHECK constraints, partial unique indexes, `EXCLUDE USING gist` overlap constraint
- ✅ Alembic initial migration: upgrade, downgrade to base and re-upgrade verified on every test run; `alembic check` reports no model/migration drift
- ✅ Auth: `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `PATCH /auth/me` (name + language only; role changes rejected)
- ✅ Argon2id password hashing; constant-work login (no email-existence timing leak); uniform failure message
- ✅ JWT (HS256, issuer + required claims, `alg=none` rejected) in HttpOnly SameSite=Lax cookie, Bearer also accepted; user re-loaded per request so deactivation applies immediately
- ✅ RBAC: admin/coordinator → all residents; family → linked; caregiver → assigned; transport staff → riders on their runs
- ✅ Unauthorized resident access returns 404 and is written to `audit_logs` (committed even though the request fails)
- ✅ `GET /residents` (search, pagination), `GET /residents/{id}`, `GET /residents/{id}/schedule?from&to` (≤31 days)
- ✅ Deterministic, idempotent synthetic seed: 20 users (all roles + 1 inactive), 12 residents, 10 family links, 6 caregivers, 2 vehicles, rolling −7…+14 day schedules (attendance, rides, meals by documented diet/allergy, activities, caregiver visits), business-rule config, agent config
- ✅ "Today/tomorrow" resolved in agency timezone (`America/New_York`), not server-local time

### Frontend
- ✅ `next build`, ESLint and `tsc --noEmit` pass (Next 16, React 19, Tailwind 4)
- 🟡 Login page with synthetic demo-account quick-fill; client auth guard (server remains the enforcement point)
- 🟡 App shell: sidebar for all 9 sections with phase markers, mobile drawer, skip link, light/dark/system theme
- 🟡 Overview page (real resident count; workflow metrics explicitly "not measured yet", no fake numbers)
- 🟡 Residents list with name search; resident detail with documented meal needs, family contacts and 7-day schedule from the API
- 🟡 Settings: profile name + preferred language saved through the API; theme
- 🟡 Placeholder pages for Assistant, Studio, Approvals, Caregivers, Workflows, Monitoring that state what is planned and when (no simulated controls)

### Infrastructure
- ✅ `docker compose up --build` builds both images and runs db → migrate → seed → API + web (verified 2026-12-17)
- 🟡 GitHub Actions CI workflow (lint, types, migrations, tests, build), written but not yet run on GitHub

## Test results

Command: `cd backend && pytest -q` against PostgreSQL 16 (docker compose `db`, database `careflow_test`)

```
44 passed in 12.09s
```

| Suite | Tests | Covers |
| --- | --- | --- |
| `tests/unit/test_security_and_time.py` | 7 | Argon2 hashing, JWT roundtrip/expired/forged/`alg=none`, agency-timezone dates, migration enum snapshot = model enums |
| `tests/integration/test_constraints.py` | 7 | Duplicate attendance, second active ride, re-book after cancel allowed, activity over capacity, overlapping caregiver visit, back-to-back visit allowed, case-insensitive unique email |
| `tests/integration/test_auth_api.py` | 15 | Login + cookie flags, case-insensitive email, bad password / unknown email / inactive user (uniform 401 + audit), validation envelope, cookie and bearer auth, expired/forged tokens, deactivated user, logout, profile update, role escalation blocked, health |
| `tests/integration/test_residents_rbac.py` | 13 | Each role's visible residents, linked detail, unlinked → 404 + audit, staff 404, schedule built from real rows (diet + allergy respected), invalid ranges, search, unauthenticated |
| `tests/integration/test_seed.py` | 2 | Seed idempotent; seat counters equal bookings and ≤ capacity |

Mutation check: deliberately letting family users see all residents made 2 RBAC tests fail (then reverted). The tests detect real authorization regressions.

Static checks: `ruff check` ✅ · `ruff format --check` ✅ · `mypy --strict app` ✅ (37 files) · `npm run lint` ✅ · `tsc --noEmit` ✅ · `npm audit --omit=dev`: 0 vulnerabilities

Manual smoke test (2026-12-17): real login from origin `localhost:3000` → CORS allows credentials only for that origin; cookie `HttpOnly; SameSite=lax`; family user lists exactly their 2 linked residents; schedule returns live rows; unlinked resident → 404; every frontend route returns 200; same flow against the Docker containers.

## Known limitations (Phase 1)

1. **UI not visually reviewed in a browser yet.** Pages build and serve, and the API calls they make are verified, but no screenshot/E2E pass has been done. Playwright arrives in Phase 5.
2. **UI strings are English only.** The language preference is stored and will drive agent replies (Phase 2); translated UI via next-intl is Phase 5.
3. **Logout is cookie-clearing only** (stateless JWT). A copied token stays valid until expiry (60 min). A `jti` denylist is planned for Phase 6.
4. **No rate limiting yet** on login (Phase 6).
5. **Frontend types are hand-maintained** to mirror the Pydantic schemas; OpenAPI codegen planned for Phase 6.
6. **Seed window is relative to the day it runs.** Re-running on a later day adds new days without touching old rows.
7. Host port **5434** for Postgres (5432/5433 were taken by local PostgreSQL installs on the dev machine).

## Next session: start Phase 2

1. `providers/`: `LLMProvider` protocol, `MockProvider` (deterministic, labeled simulated), one real adapter behind an env key.
2. `schemas/agents.py`: `Intent`, `ExecutionPlan`, `PlanTask`, `ProposedAction`, `ToolResult`.
3. Read tools + `prepare_*` tools for attendance, transportation and meals, with per-agent allow-lists and per-call resident authorization.
4. LangGraph graph (intake → plan → clarify ⏸ → parallel checks → respond) on `AsyncPostgresSaver`.
5. Conversations/messages API + SSE event stream.
6. Tests: absence scenario plan, clarification, unauthorized resident via agent, out-of-scope handoff, restart-resume.
