# CareFlow AI: Architecture

> Status: **design baseline (Phase 1)**. Sections marked *(planned)* describe components that are not built yet. See [PROGRESS.md](PROGRESS.md) for what actually exists and is tested.

CareFlow AI is a portfolio prototype of a multi-agent orchestration platform for a **fictional** home care and adult day care agency. All residents, staff, schedules and notifications are synthetic. No clinical advice, real messaging or live care operations.

---

## 1. Guiding principle: agents propose, the backend disposes

The single most important design decision:

| Layer | May do | May **not** do |
| --- | --- | --- |
| LLM agents (supervisor, specialists, verifier) | Understand intent, plan, call **read-only** tools, prepare **proposed actions** as typed Pydantic objects, explain results | Write to the database, decide permissions, decide capacity, mark anything as "done" |
| Deterministic backend (services, rules engine, executor) | Authorize, validate, enforce capacity/deadlines/diet rules, execute mutations in transactions, record outcomes | Invent intent or free text |

**Why:** an LLM can be prompt-injected, hallucinate a record ID, or claim success it didn't achieve. If every mutation goes through deterministic code that re-checks permissions and business rules *at execution time*, the worst an LLM failure can do is produce a bad *proposal*, which a human then sees on an approval card and the rules engine rejects. This is also what makes the system explainable in an interview: "the model never touches the database."

---

## 2. System overview

```text
┌──────────────────────────────────────────────────────────────────────┐
│ Next.js 16 (App Router, TypeScript, Tailwind, shadcn/ui)             │
│  Assistant · Dashboard · Orchestration Studio (React Flow) · Approvals│
│  Residents · Caregivers · Workflow History · Monitoring · Settings    │
└───────────────┬───────────────────────────────▲──────────────────────┘
        REST (JSON, cookie auth)        SSE (workflow events)
┌───────────────▼───────────────────────────────┴──────────────────────┐
│ FastAPI  /api/v1                                                      │
│  security/ (JWT cookie, RBAC policies, rate limit)                    │
│  api/ routers ──► services/ ──► repositories/ ──► SQLAlchemy models   │
│                      │                                                │
│                      ▼                                                │
│  orchestration/ LangGraph StateGraph            (planned, Phase 2)    │
│   intake → supervisor_plan → [clarify ⏸] → specialist checks (fan-out)│
│   → verify (LLM verifier + rules engine) → [approval ⏸] → execute     │
│   → notify → respond                                                  │
│  providers/ LLM abstraction: mock (default) | gemini                  │
│             (more vendors plug in behind the same LLMProvider)        │
│  observability/ structlog + OpenTelemetry/LangSmith (redacted)        │
└───────────────┬───────────────────────────────────────────────────────┘
                │ asyncpg
┌───────────────▼───────────────────────────────────────────────────────┐
│ PostgreSQL 16                                                         │
│  domain tables · workflow/audit tables · LangGraph checkpoint tables  │
└───────────────────────────────────────────────────────────────────────┘
```

### Backend layering (dependency direction is strictly downward)

| Package | Responsibility |
| --- | --- |
| `api/` | HTTP routers, request/response schemas, dependency injection. No business logic. |
| `security/` | Password hashing (Argon2), JWT issue/verify, `CurrentUser` dependency, RBAC policy functions (`can_access_resident`, `require_roles`). |
| `services/` | Use cases. Own transactions. Call rules engine and repositories. The **only** place mutations happen. |
| `rules/` *(Phase 3)* | Pure, deterministic business rules (capacity, deadlines, diet, overlap). Return typed `RuleViolation`s. |
| `repositories/` | Query helpers over SQLAlchemy. No authorization decisions. |
| `models/` | SQLAlchemy 2.0 ORM models = the database schema. |
| `schemas/` | Pydantic v2 models for API I/O, tool args, agent outputs, plans. |
| `agents/`, `prompts/`, `tools/`, `orchestration/`, `state/`, `memory/`, `providers/` | The agent system (Phase 2+). Tools call services; agents call tools. |
| `observability/` | Logging config, request IDs, tracing, redaction. |
| `database/` | Engine/session factory, seed data loader. |

---

## 3. Agent workflow design *(Phase 2 built: supervisor + attendance, transportation, meals; approval execution and agents 5–8 planned)*

> As built in Phase 2 (`backend/app/orchestration/graph.py`): `intake → plan → [ask_clarification → await_clarification ⏸ → plan] → schedule ⇄ run_task (Send waves) → present → await_approval ⏸`, with `handoff` and `respond` terminals. `schedule` dispatches every task whose dependencies succeeded as one parallel wave and marks dependents of failed tasks `skipped`. `present` computes the plan hash, stores a pending `approval_requests` row and the plan card. The verifier and execution nodes below arrive in Phases 3–4.

### 3.1 Agents

| # | Agent | Read tools (run freely during planning) | Prepares (proposal only) |
| --- | --- | --- | --- |
| 1 | Supervisor | `get_resident_profile` | The execution plan; final response |
| 2 | Attendance | `get_attendance_schedule` | `prepare_attendance_update` |
| 3 | Transportation | `get_transportation_schedule`, `check_vehicle_capacity` | `prepare_ride_cancellation`, `prepare_ride_booking` |
| 4 | Meals | `get_meal_preferences` | `prepare_meal_update` |
| 5 | Caregiver | `get_available_caregivers`, `check_caregiver_conflicts` | `prepare_caregiver_assignment` |
| 6 | Activities | `get_available_activities` | `prepare_activity_reservation` |
| 7 | Notification | (none) | Notification text; delivery is `send_simulated_notification` executed by backend |
| 8 | Verifier | read access to the plan + tool results | `VerificationReport` (advisory) |

`submit_approved_workflow` is **not** an LLM tool. It is the backend executor, triggered only by an approval API call.

Tool permissions are enforced in code: each agent is constructed with an explicit allow-list, and the tool layer additionally re-checks the authenticated user's access to the `resident_id` argument. So an LLM that "decides" to call another resident's tool is rejected.

### 3.2 LangGraph state (`WorkflowState`, Pydantic)

```python
class WorkflowState(BaseModel):
    workflow_id: UUID
    conversation_id: UUID
    user_id: UUID                 # authenticated actor, never from LLM
    user_roles: list[Role]
    resident_ids: list[UUID]      # resolved + authorized
    language: Literal["en", "gu", "hi"]
    request_text: str
    intent: Intent | None
    plan: ExecutionPlan | None    # tasks with ids, agent, inputs, depends_on
    plan_version: int
    plan_hash: str | None         # sha256 of canonical JSON of proposed actions
    task_status: dict[str, TaskStatus]
    tool_results: dict[str, ToolResult]
    proposed_actions: list[ProposedAction]
    verification: VerificationReport | None
    rule_violations: list[RuleViolation]
    approval: ApprovalDecision | None
    execution_results: dict[str, ExecutionResult]
    retries: dict[str, int]
    errors: list[WorkflowError]
    iterations: int               # bounded; hard stop at MAX_ITERATIONS
    final_response: str | None
```

### 3.3 Graph

```text
START
  │
intake ─────────────── out of scope / unsafe? ──► safe_handoff ──► END
  │
supervisor_plan  (LLM → ExecutionPlan, schema-validated; retry ×2 on invalid output)
  │
  ├─ missing resident/date? ──► clarify ⏸ interrupt() ──► supervisor_plan
  │
specialist_checks  (LangGraph Send API: one branch per *independent* task,
  │                 dependent tasks wait for their prerequisites' results)
  │
verify   (LLM verifier: advisory · rules engine: blocking)
  │
  ├─ blocking violation ──► respond (explain) / escalate_to_coordinator
  │
approval ⏸ interrupt()  ← resumed only by POST /workflows/{id}/approval
  │      approve(plan_version, plan_hash) │ reject │ modify │ escalate
  │                                        └─ modify → supervisor_plan (plan_version+1, re-approval)
execute  (deterministic; per-task transaction, idempotency key,
  │       bounded retries w/ exponential backoff; records each outcome)
  │
notify   (only for tasks whose execution_result == succeeded)
  │
respond  (supervisor summarizes ACTUAL per-task outcomes, in user language)
  │
END
```

**Why LangGraph:** it gives us durable checkpoints (`AsyncPostgresSaver`), first-class `interrupt()` for human approval and clarification, `Send` for dynamic parallel fan-out, and conditional edges, all with a graph we can visualize in React Flow. A workflow interrupted by a restart resumes from the last checkpoint.

### 3.4 Approval binding (FR-07)

An `approval_requests` row stores `workflow_id`, `plan_version`, `plan_hash`, the proposed actions snapshot, and `requested_for_user_id`. The approve endpoint must receive the same `plan_version` + `plan_hash` the user saw. The executor re-computes the hash from the checkpointed plan; any mismatch → `409 stale_approval`. Approval does **not** bypass the rules engine: rules are re-run inside the execution transaction.

### 3.5 Idempotency and partial failure (FR-10, Scenario 4)

- Each proposed action has `idempotency_key = sha256(workflow_id, plan_version, task_id)`. `tool_executions.idempotency_key` is UNIQUE. Re-running the executor (double-click, retry, resume after crash) finds the existing row and returns the recorded result instead of acting twice.
- Domain tables carry their own natural uniqueness (e.g. one attendance record per resident per date; one *active* ride booking per resident/date/direction, via partial unique index), so even a bug in the executor can't double-book.
- Each task executes in its **own** transaction. Attendance can succeed and ride cancellation can fail; both outcomes are recorded separately, the failed task is retried with backoff up to N times, then escalated. The final response is generated from `execution_results`, never from the plan, so the system cannot claim a success it didn't have.

### 3.6 Concurrency and capacity

Vehicle and activity capacity are checked with `SELECT … FOR UPDATE` on the parent row (vehicle run / activity) inside the booking transaction, plus a `CHECK` constraint as a last line of defence. Caregiver overlap is prevented with a PostgreSQL `EXCLUDE USING gist` constraint on `(caregiver_id, tstzrange(start, end))` for active assignments.

---

## 4. Database schema

PostgreSQL 16. UUID primary keys (`gen_random_uuid()`), `timestamptz` everywhere, `created_at`/`updated_at` on every table. Enums are PostgreSQL enums managed by Alembic.

### 4.1 Identity and access

| Table | Key columns | Constraints / notes |
| --- | --- | --- |
| `users` | id, email, full_name, password_hash, role (`admin` · `family` · `coordinator` · `caregiver` · `transport_staff`), preferred_language (`en`·`gu`·`hi`), is_active, last_login_at | `email` unique (case-insensitive via `lower(email)` unique index) |
| `residents` | id, first_name, last_name, date_of_birth, preferred_language, service_area, mobility_notes, is_active | Synthetic only |
| `resident_family_links` | id, resident_id → residents, user_id → users, relationship_label (user → resident, e.g. "daughter"), resident_relationship (resident → user, e.g. "father"), is_primary_contact, can_approve_changes | unique (resident_id, user_id); `resident_relationship` lets "my father" resolve to exactly one resident |
| `caregivers` | id, user_id → users (nullable), full_name, languages text[], skills text[], service_areas text[], is_active | GIN index on languages, skills |

### 4.2 Care operations

| Table | Key columns | Constraints / notes |
| --- | --- | --- |
| `caregiver_availability` | id, caregiver_id, weekday (0–6), start_time, end_time | CHECK start < end |
| `caregiver_assignments` | id, caregiver_id, resident_id, starts_at, ends_at, service_type, status (`scheduled`·`completed`·`cancelled`), workflow_id | EXCLUDE gist on (caregiver_id, tstzrange) WHERE status='scheduled' |
| `attendance_records` | id, resident_id, service_date, status (`scheduled`·`attended`·`absent`·`cancelled`), reason, updated_by, workflow_id | UNIQUE (resident_id, service_date) |
| `transport_vehicles` | id, name, capacity, wheelchair_capacity, service_areas text[] | capacity > 0 |
| `transport_runs` | id, vehicle_id, service_date, direction (`pickup`·`dropoff`·`outing`), departs_at, driver_user_id, seats_booked | UNIQUE (vehicle_id, service_date, direction, departs_at); CHECK seats_booked ≥ 0 |
| `transport_bookings` | id, run_id, resident_id, service_date, direction, status (`booked`·`cancelled`), pickup_address_label, workflow_id | Partial UNIQUE (resident_id, service_date, direction) WHERE status='booked' |
| `meal_options` | id, service_date, meal_type (`breakfast`·`lunch`), name, diet_tags text[] (`vegetarian`·`jain`·`vegan`·`diabetic_friendly`·`nut_free`…), allergens text[] | |
| `resident_meal_preferences` | id, resident_id, diet_tags text[], allergy_restrictions text[], notes, documented_by, documented_at | UNIQUE (resident_id) |
| `meal_reservations` | id, resident_id, meal_option_id, service_date, meal_type, status (`reserved`·`cancelled`), workflow_id | Partial UNIQUE (resident_id, service_date, meal_type) WHERE status='reserved' |
| `activities` | id, title, category (`recreation`·`cultural`·`religious`·`outing`), starts_at, ends_at, location_label, capacity, seats_reserved, requires_transport | CHECK seats_reserved ≤ capacity |
| `activity_reservations` | id, activity_id, resident_id, status (`reserved`·`cancelled`), workflow_id | Partial UNIQUE (activity_id, resident_id) WHERE status='reserved' |

### 4.3 Conversations and execution

| Table | Key columns | Constraints / notes |
| --- | --- | --- |
| `conversations` | id, user_id, title, language, archived_at | index (user_id, updated_at desc) |
| `messages` | id, conversation_id, role (`user`·`assistant`·`system`), content, content_type (`text`·`card`), payload jsonb, workflow_id | full-text index on content (search) |
| `workflows` | id, conversation_id, user_id, status (`planning`·`awaiting_clarification`·`awaiting_approval`·`executing`·`completed`·`partially_completed`·`failed`·`rejected`·`escalated`·`needs_review`), intent, plan jsonb, plan_version, plan_hash, final_response, error, started_at, completed_at | index (status), (user_id, created_at) |
| `workflow_tasks` | id, workflow_id, task_key, agent, description, inputs jsonb, depends_on text[], status, requires_approval, result jsonb, error, retry_count | UNIQUE (workflow_id, task_key) |
| `workflow_events` | id (bigserial), workflow_id, event_type, payload jsonb, created_at | Append-only; drives SSE + replay via `Last-Event-ID` |
| `agent_executions` | id, workflow_id, agent, prompt_version_id, provider, model, input_tokens, output_tokens, latency_ms, cost_usd (nullable = unknown), status, error | NULL ≠ 0: "missing metric" vs "zero usage" (FR-11) |
| `tool_executions` | id, workflow_id, task_id, agent, tool_name, is_mutation, args jsonb (redacted), result jsonb, status, idempotency_key, attempt, latency_ms | UNIQUE (idempotency_key) WHERE is_mutation |
| `approval_requests` | id, workflow_id, plan_version, plan_hash, summary jsonb, status (`pending`·`approved`·`rejected`·`modified`·`escalated`·`stale`), requested_for_user_id, decided_by, decided_at, decision_note | UNIQUE (workflow_id, plan_version) |
| `notifications` | id, workflow_id, recipient_user_id, recipient_label, channel (`in_app_simulated`), category, language, body, is_simulated (always true), read_at | |
| `audit_logs` | id, actor_user_id, action, entity_type, entity_id, resident_id, decision (`allowed`·`denied`), reason, request_id, metadata jsonb | Append-only; index (entity_type, entity_id), (actor_user_id, created_at) |

### 4.4 Configuration

| Table | Key columns | Notes |
| --- | --- | --- |
| `agent_configs` | id, agent (unique), provider, model, temperature, max_tokens, enabled, active_prompt_version_id | Editable in Settings |
| `prompt_versions` | id, agent, version, system_prompt, output_schema_name, changelog, created_by | UNIQUE (agent, version); prompts are immutable once created |
| `business_rule_configs` | id, key (unique), value jsonb, description, is_illustrative | e.g. `change_deadline_hour_local = 18`; flagged as illustrative, not real agency policy |

LangGraph's own checkpoint tables (`checkpoints`, `checkpoint_blobs`, `checkpoint_writes`) are created by `AsyncPostgresSaver.setup()` and are **not** managed by Alembic.

**Why keep operational state separate from conversation text:** chat messages are untrusted user/LLM text. Bookings, attendance and approvals live in typed, constrained tables so that the source of truth can't be corrupted by a conversation, and audits don't depend on parsing prose.

---

## 5. Security model

- **Authentication:** email + password (Argon2id). Short-lived JWT (HS256) in an `HttpOnly`, `SameSite=Lax` cookie; `Secure` in production. Bearer header also accepted for API clients/tests.
- **Authorization:** every endpoint depends on `CurrentUser`. Role checks via `require_roles(...)`. Resident-scoped data goes through `can_access_resident(user, resident_id)`:
  - `admin`, `coordinator`: all residents
  - `family`: only residents linked in `resident_family_links`
  - `caregiver`: residents with a current/upcoming assignment
  - `transport_staff`: transport data for residents on their runs only
- **Denials are audited** (`audit_logs.decision = 'denied'`), and return `404` for resident records a user isn't linked to (don't leak existence).
- **LLM safety (Phase 2+):** user text is passed as data inside delimited blocks; tools take typed IDs, never free text SQL; resident IDs from the LLM are re-authorized; out-of-scope/clinical/emergency requests → safe handoff message; PII redacted before traces leave the process.
- **Secrets:** only via environment variables; `.env` is git-ignored; `.env.example` holds placeholders.

---

## 6. Streaming and observability

- **SSE** (`GET /api/v1/workflows/{id}/events`): polls `workflow_events` (0.35 s) and pushes new rows; supports reconnect with `Last-Event-ID`. The runner appends a `stream_end` event after every run segment (finish or interrupt); the stream closes once that is delivered and the workflow is in a resting status, and the client closes its `EventSource` on it. **Why SSE over WebSockets:** traffic is server→client only, SSE works through proxies, auto-reconnects, and is trivial in both FastAPI and the browser.
- **Logs:** structlog JSON with `request_id`, `user_id`, `workflow_id`.
- **Traces (Phase 6):** OpenTelemetry spans per node/agent/tool; optional LangSmith. Token/cost metrics are stored per `agent_executions` row; `NULL` means unknown.

---

## 7. Architecture decision records (ADR summary)

| # | Decision | Alternatives | Why |
| --- | --- | --- | --- |
| 1 | LLMs propose, backend executes | Let agents call mutation tools | Safety, auditability, idempotency; LLM failures can't corrupt data |
| 2 | LangGraph for orchestration | CrewAI, AutoGen, hand-rolled loop | Durable Postgres checkpoints, `interrupt()` for HITL, `Send` for parallelism, explicit graph |
| 3 | PostgreSQL for everything (domain + checkpoints + events) | Redis/Kafka for events | One durable store is enough at prototype scale; exclusion and partial unique constraints do real work |
| 4 | SQLAlchemy 2.0 async + Alembic | SQLModel, raw SQL | Mature migrations; typed `Mapped[]` models |
| 5 | JWT in HttpOnly cookie | localStorage token, sessions table | No JS-readable token (XSS), stateless, still simple |
| 6 | SSE + event table | WebSockets | One-way stream, replayable, simple |
| 7 | Deterministic mock LLM provider | Always call a paid API | Free, reproducible demos and tests; outputs are labeled `simulated` |
| 8 | Workflow runs as background asyncio task in API process | Celery/arq worker | Simplest thing that works; checkpointing makes a later move to a worker mechanical. Documented limitation. |
| 9 | Pydantic for every boundary (API, tool args, agent output, state) | dicts | Invalid LLM output is caught at the boundary and retried, not propagated |
| 10 | Next.js App Router + shadcn/ui + React Flow + Recharts | Streamlit | Requirement: original SaaS-grade UI with a live graph |
| 11 | Gemini (`google-genai`, `gemini-3.8-flash`) as the first real provider; automatic function calling disabled | Anthropic/OpenAI first; SDK auto-calling | Owner's choice; has a free tier. Disabling auto-calling keeps tool execution in our registry, where allow-lists, validation and authorization live |
| 12 | Graph state is plain JSON (TypedDict); live dependencies injected via LangGraph `context` | Pydantic models / objects in state | Checkpoints stay portable and safely serializable; DB pools and clients never enter a checkpoint |
| 13 | Safety screen + safety messages are deterministic code/templates | Let the LLM classify and phrase emergencies | An emergency answer must be right every time and must not depend on a model call succeeding |
| 14 | Specialist actions are accepted only from `prepare_*` tool results and only for the plan's resident/date | Trust the model's summary | Prevents a model from slipping in changes for another person or day |
| 15 | `python -m app.serve` (Selector event loop) for local dev on Windows | Plain `uvicorn` | psycopg async (checkpointer) can't run on the Proactor loop uvicorn uses on Windows |
