# CareFlow AI: Progress

Last updated: **2026-12-17**, end of the Phase 2 session and GitHub sync.

Legend: ✅ implemented **and** covered by passing automated tests · 🟡 implemented, verified manually only · ⬜ not started

## Phase status

| Phase | Status |
| --- | --- |
| 1. Foundation | ✅ Complete (commit `ce9a3d2`) |
| 2. Core multi-agent vertical slice | ✅ Complete (exit criteria met with the mock provider; see limitations for Gemini) |
| 3. Workflow reliability (approval, rules engine, execution) | ⬜ Next |
| 4. Additional agents | ⬜ |
| 5. Advanced frontend | ⬜ (Assistant page started early) |
| 6. Production-minded engineering | ⬜ (CI workflow file exists; not yet run on GitHub) |
| 7. Portfolio preparation | ⬜ |

## Phase 2 checklist

### Agent system

- ✅ LangGraph `StateGraph` with Postgres checkpointer (`AsyncPostgresSaver`): intake → plan → clarify ⏸ → schedule ⇄ run_task (parallel `Send` waves) → present → await_approval ⏸; handoff and respond terminals
- ✅ Supervisor produces a typed `SupervisorDecision` (intent, resident, date, tasks with dependencies); validated as a DAG (`ExecutionPlan`: duplicates, unknown deps, cycles, agent/operation mismatch rejected)
- ✅ Dependency-aware parallel execution: attendance first, then transportation + meals dispatched in the same wave; dependents of a failed task are marked skipped, not run on bad inputs
- ✅ Specialist agents (attendance, transportation, meals) run a bounded tool-calling loop (max 6 steps); concurrent tool calls within a turn
- ✅ Agents only *prepare* changes: proposed actions are built by `prepare_*` tools from real rows; tool sessions are always rolled back; no domain row changes during planning (asserted in tests)
- ✅ Actions proposed for a resident or date outside the plan are discarded (mutation-tested)
- ✅ Plan fingerprint (`plan_hash`) and `approval_requests` row (pending) created when changes are proposed; older pending versions marked stale
- ✅ Clarification for missing resident/date/request, in the user's language; bounded rounds, then escalation to a human (`needs_review`)
- ✅ Workflow resumes after a process restart (new runner + new checkpointer pool continue the interrupted thread)
- ✅ Safety: deterministic emergency/clinical screen runs before any LLM call (emergency → 911 message + escalated, clinical → coordinator handoff); unsupported and unrelated requests answered safely; safety texts are fixed templates, not model output
- ✅ Unauthorized resident chosen by the model → workflow rejected, no tools run, audited (mutation-tested)
- ✅ Bounded retries with exponential backoff for provider errors/invalid structured output; persistent failure fails the workflow honestly ("I haven't changed anything")
- ✅ Partial results: one specialist failing still yields a plan for the rest, with the missing part named to the user
- ✅ English / Gujarati / Hindi: reply language follows the script the user wrote in, else their saved preference

### Tools, providers, prompts

- ✅ Tool registry enforces per-agent allow-lists, Pydantic argument validation (extra fields rejected), server-side resident re-authorization, timeouts; every call recorded in `tool_executions`, denials in `audit_logs`
- ✅ Tools: `get_resident_profile`, `get_attendance_schedule`, `prepare_attendance_update`, `get_transportation_schedule`, `check_vehicle_capacity`, `prepare_ride_cancellation`, `get_meal_preferences`, `get_meal_reservations`, `prepare_meal_update`; prepare tools refuse past dates
- ✅ Provider abstraction (`LLMProvider`) with deterministic **mock** provider (labelled simulated everywhere)
- 🟡 **Gemini** provider (`google-genai`, default model `gemini-3.8-flash`): message/tool/structured-output conversion, usage, error mapping and thought-signature replay are unit-tested against SDK types with a fake client. **Not yet run against the live Gemini API** (no key used, no charges incurred)
- ✅ Per-agent config (`agent_configs.provider/model = default` follows `LLM_PROVIDER`); missing `GOOGLE_API_KEY` fails clearly
- ✅ Versioned prompts (`app/prompts/*.md` → immutable `prompt_versions` rows, active version per agent); every model call records its prompt version, provider, model, latency, tokens and estimated cost (NULL when unknown)

### API and UI

- ✅ `POST/GET /conversations`, `GET /conversations/{id}/messages`, `POST /conversations/{id}/messages` (202; starts a workflow or resumes a pending clarification; 409 while one is running)
- ✅ `GET /workflows`, `GET /workflows/{id}` (tasks, agent calls, pending approval), `GET /workflows/{id}/events` (SSE, `Last-Event-ID` resume, closes after `stream_end`)
- ✅ Ownership: other family members get 404 for conversations and workflows; coordinators can oversee workflows
- 🟡 AI Assistant page: conversations list, chat thread, suggested prompts, plan / handoff / clarification cards, live agent-activity panel (task status, tool calls, parallel waves, simulated badge). Builds, lints and type-checks; not yet reviewed visually in a browser
- 🟡 `python -m app.serve` entrypoint (Selector event loop for psycopg on Windows); verified live with a real HTTP + SSE run

## Test results

Command: `cd backend && pytest -q` against PostgreSQL 16 (docker compose `db`, database `careflow_test`), mock provider only.

```text
93 passed in 27.45s
```

| Suite | Tests | Covers |
| --- | --- | --- |
| `unit/test_security_and_time.py` | 7 | Argon2, JWT (expired/forged/`alg=none`), agency timezone, migration enum snapshot |
| `unit/test_agents_unit.py` | 27 | Date parsing (en/gu/hi), safety screen, language detection, mock supervisor planning and clarification, plan DAG validation, plan-hash stability, prompt files, cost = unknown vs 0, Gemini adapter (tool calls, structured output, error mapping, content replay) |
| `integration/test_constraints.py` | 7 | DB constraints: duplicates, capacity, caregiver overlap, unique email |
| `integration/test_auth_api.py` | 14 | Login/logout/me/profile, uniform failures, token checks, audit |
| `integration/test_residents_rbac.py` | 14 | Per-role resident visibility, 404 + audited denials, schedules from real rows |
| `integration/test_seed.py` | 2 | Seed idempotent; seat counters consistent |
| `integration/test_workflows.py` | 15 | Absence scenario (parallel waves, 5 proposed actions, no data changed, tool allow-lists, simulated metrics), clarify + restart + resume, ambiguous resident, rogue resident rejected + audited, emergency before any LLM, clinical/unsupported/unrelated, nothing to change, Gujarati reply, transient retry, persistent failure, partial failure, skipped dependents, out-of-plan actions discarded |
| `integration/test_tools_and_api.py` | 7 | Tool allow-list, resident re-authorization, argument validation, past dates; HTTP conversation flow with SSE + clarification resume + cross-user 404 + coordinator oversight; 409 while running; message validation |

Mutation checks (deliberately broken, then restored):

- Family users allowed to see all residents → 2 RBAC tests failed (Phase 1).
- Specialist accepting actions for any resident → `test_specialist_changes_outside_the_plan_are_discarded` failed.
- Plan node skipping resident authorization → `test_model_choosing_an_unlinked_resident_is_rejected_and_audited` failed.

Static checks: `ruff check` ✅ · `ruff format --check` ✅ · `mypy --strict app` ✅ (64 files) · `alembic check` ✅ · `npm run lint` ✅ · `tsc --noEmit` ✅ · `next build` ✅

Manual verification (2026-12-17):

- Local server via `python -m app.serve`: absence request over HTTP; SSE delivered the full event sequence, with transportation and meals running concurrently in wave 2; status `awaiting_approval` with 5 proposed actions.
- Docker stack rebuilt (`docker compose up --build`): Gujarati request from a Gujarati-speaking family member produced a Gujarati plan summary; meal cancellations matched the resident's documented Jain diet; `/assistant` served by the frontend container.

## Known limitations

1. **Gemini path not exercised live.** It is unit-tested with SDK types only. To try it: set `LLM_PROVIDER=gemini` and `GOOGLE_API_KEY` (Gemini's free tier covers `gemini-3.8-flash`); this sends synthetic data to Google.
2. **Mock understanding is keyword-based.** It handles the demo scenarios in three languages but not free-form phrasing; that is what a real model is for.
3. **Approval can't be given yet.** Workflows stop at `awaiting_approval`; approve/modify/reject/escalate and execution are Phase 3.
4. **Crash mid-run isn't auto-resumed yet.** Interrupted-at-a-pause workflows resume; a process killed *during* planning leaves the workflow `planning` until Phase 3 adds startup recovery.
5. **Single API process.** Workflows run as background tasks with in-memory per-workflow locks; scaling out needs a worker queue (documented ADR 8).
6. **SSE polls the event table** every 0.35 s (simple and replayable); Postgres `LISTEN/NOTIFY` would cut latency.
7. **Safety screen over-triggers by design** (e.g. "fell asleep" matches "fell").
8. UI strings are English; agent replies are multilingual. UI not yet reviewed visually.
9. Earlier Phase 1 limitations still apply (stateless logout, no rate limiting, hand-maintained frontend types).

## Next session: Phase 3

1. Approval API (`approve` / `reject` / `modify` / `escalate`) bound to `(workflow, plan_version, plan_hash, user)`; resume `await_approval`.
2. Rules engine (change deadline, capacity, duplicates, diet/allergy, service area) re-run inside execution transactions.
3. Deterministic executor: per-action transaction, idempotency key, bounded retries, recorded outcomes; notify only on success; final message from real outcomes.
4. Fault injection for tests: tool timeout, transport failure (Scenario 4), duplicate approval, stale approval, restart during execution.
5. Approval Center + Workflow History pages.
