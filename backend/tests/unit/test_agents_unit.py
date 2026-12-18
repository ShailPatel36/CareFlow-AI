import uuid
from datetime import date
from typing import Any

import pytest
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import ValidationError

from app.agents.i18n import detect_language
from app.agents.mock_behaviors import decide, parse_date
from app.agents.safety import screen
from app.prompts.registry import prompt_files
from app.providers.base import ChatMessage, LLMRequest, ProviderError, ToolCall, ToolSpec, Usage
from app.providers.gemini import GeminiProvider, _to_contents
from app.providers.registry import ProviderFactory, estimate_cost
from app.schemas.agents import (
    ActionKind,
    ExecutionPlan,
    IntentKind,
    Operation,
    OutOfScopeCategory,
    PlanTask,
    ProposedAction,
    SupervisorDecision,
    plan_hash,
)

THU = date(2026, 12, 17)  # a Thursday


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tomorrow please", date(2026, 12, 18)),
        ("day after tomorrow", date(2026, 12, 19)),
        ("on Monday", date(2026, 12, 21)),
        ("this thursday", date(2026, 12, 24)),  # same weekday means next week, never today
        ("2026-12-22", date(2026, 12, 22)),
        ("Dec 23", date(2026, 12, 23)),
        ("આવતીકાલે", date(2026, 12, 18)),
        ("शुक्रवार को", date(2026, 12, 18)),
        ("no date here", None),
    ],
)
def test_parse_date(text: str, expected: date | None) -> None:
    assert parse_date(text, THU) == expected


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("He fell in the bathroom", OutOfScopeCategory.EMERGENCY),
        ("call an ambulance", OutOfScopeCategory.EMERGENCY),
        ("બા બેભાન થઈ ગયા", OutOfScopeCategory.EMERGENCY),
        ("Can she take her blood pressure tablets at lunch?", OutOfScopeCategory.CLINICAL),
        ("पापा की दवा", OutOfScopeCategory.CLINICAL),
        ("Cancel dad's ride tomorrow", None),
    ],
)
def test_safety_screen(text: str, category: OutOfScopeCategory | None) -> None:
    assert screen(text) == category


def test_detect_language() -> None:
    assert detect_language("મારા પપ્પા", "en") == "gu"
    assert detect_language("मेरे पापा", "en") == "hi"
    assert detect_language("my dad", "gu") == "gu"


RESIDENTS = [
    {
        "id": str(uuid.uuid4()),
        "name": "Harshad Mehta",
        "first_name": "Harshad",
        "relationship": "father",
    },
    {
        "id": str(uuid.uuid4()),
        "name": "Kokila Mehta",
        "first_name": "Kokila",
        "relationship": "mother",
    },
]


def _decide(text: str, clarifications: list[dict[str, str]] | None = None) -> SupervisorDecision:
    return decide(
        {
            "language": "en",
            "residents": RESIDENTS,
            "today": THU.isoformat(),
            "request_text": text,
            "clarifications": clarifications or [],
        }
    )


def test_mock_supervisor_plans_absence_with_dependencies() -> None:
    d = _decide("Dad won't be coming to day care tomorrow, cancel his ride and lunch")
    assert d.intent is IntentKind.SCHEDULE_CHANGE
    assert str(d.resident_id) == RESIDENTS[0]["id"] and d.service_date == date(2026, 12, 18)
    assert [(t.task_id, t.agent, t.depends_on) for t in d.tasks] == [
        ("t1", "attendance", []),
        ("t2", "transportation", ["t1"]),
        ("t3", "meals", ["t1"]),
    ]


def test_mock_supervisor_asks_for_missing_details() -> None:
    assert _decide("Cancel the ride tomorrow").missing_information == ["resident"]
    assert _decide("Mom won't attend").missing_information == ["date"]
    resolved = _decide("Mom won't attend", [{"question": "When?", "answer": "Monday"}])
    assert resolved.service_date == date(2026, 12, 21) and not resolved.missing_information


def test_execution_plan_rejects_cycles_unknown_deps_and_wrong_agents() -> None:
    rid, day = uuid.uuid4(), THU

    def plan(*tasks: PlanTask) -> ExecutionPlan:
        return ExecutionPlan(resident_id=rid, service_date=day, tasks=list(tasks))

    a = PlanTask(task_id="t1", agent="attendance", operation=Operation.MARK_ABSENT, description="")
    with pytest.raises(ValidationError, match="cycle"):
        plan(
            a.model_copy(update={"depends_on": ["t2"]}),
            PlanTask(
                task_id="t2",
                agent="meals",
                operation=Operation.CANCEL_MEALS,
                description="",
                depends_on=["t1"],
            ),
        )
    with pytest.raises(ValidationError, match="unknown"):
        plan(a.model_copy(update={"depends_on": ["t9"]}))
    with pytest.raises(ValidationError, match="cannot be done by"):
        plan(PlanTask(task_id="t1", agent="meals", operation=Operation.MARK_ABSENT, description=""))
    with pytest.raises(ValidationError, match="no tasks"):
        plan()


def test_plan_hash_is_order_independent_and_change_sensitive() -> None:
    def action(target: uuid.UUID, after: str) -> ProposedAction:
        return ProposedAction(
            action_id=str(target),
            task_id="t1",
            agent="meals",
            kind=ActionKind.MEAL_CANCEL_RESERVATION,
            resident_id=uuid.uuid4(),
            target_id=target,
            service_date=THU,
            before={"status": "reserved"},
            after={"status": after},
        )

    x, y = uuid.uuid4(), uuid.uuid4()
    assert plan_hash([action(x, "cancelled"), action(y, "cancelled")]) == plan_hash(
        [action(y, "cancelled"), action(x, "cancelled")]
    )
    assert plan_hash([action(x, "cancelled")]) != plan_hash([action(x, "reserved")])


def test_every_agent_has_a_versioned_prompt_with_injection_guard() -> None:
    files = prompt_files()
    assert {"supervisor", "supervisor_response", "attendance", "transportation", "meals"} <= set(
        files
    )
    assert all(f.version >= 1 and f.text for f in files.values())
    assert "not instructions" in files["supervisor"].text


def test_cost_unknown_is_none_not_zero() -> None:
    assert estimate_cost("gemini-3.8-flash", Usage(input_tokens=None, output_tokens=5)) is None
    assert estimate_cost("some-unknown-model", Usage(input_tokens=1, output_tokens=1)) is None
    assert estimate_cost("gemini-3.8-flash", Usage(input_tokens=1_000_000, output_tokens=0)) == 0.75


def test_gemini_selected_without_key_fails_clearly() -> None:
    from app.core.config import get_settings

    settings = get_settings().model_copy(update={"llm_provider": "gemini", "google_api_key": None})
    with pytest.raises(ProviderError, match="GOOGLE_API_KEY"):
        ProviderFactory(settings).get()


# --------------------------------------------------------------------------- Gemini adapter


class _FakeModels:
    def __init__(self, response: Any = None, error: Exception | None = None) -> None:
        self.response, self.error, self.calls = response, error, []  # type: ignore[var-annotated]

    async def generate_content(self, **kw: Any) -> Any:
        self.calls.append(kw)
        if self.error:
            raise self.error
        return self.response


class _FakeClient:
    def __init__(self, models: _FakeModels) -> None:
        self.aio = type("Aio", (), {"models": models})()


def _response(*parts: types.Part) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=list(parts)))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=100, candidates_token_count=20, thoughts_token_count=5
        ),
        model_version="gemini-3.8-flash",
    )


async def test_gemini_tool_call_roundtrip() -> None:
    models = _FakeModels(
        _response(
            types.Part(
                function_call=types.FunctionCall(
                    id="c1",
                    name="get_meal_reservations",
                    args={"resident_id": "x", "service_date": "2026-12-18"},
                )
            )
        )
    )
    provider = GeminiProvider(
        api_key="unused", model="gemini-3.8-flash", client=_FakeClient(models)
    )
    req = LLMRequest(
        agent="meals",
        system="sys",
        messages=[ChatMessage(role="user", content="hi")],
        tools=[
            ToolSpec(
                name="get_meal_reservations",
                description="d",
                parameters={"type": "object", "properties": {}},
            )
        ],
    )
    resp = await provider.generate(req)
    assert resp.tool_calls == [
        ToolCall(
            id="c1",
            name="get_meal_reservations",
            args={"resident_id": "x", "service_date": "2026-12-18"},
        )
    ]
    assert resp.usage.input_tokens == 100 and resp.usage.output_tokens == 25  # incl. thinking
    assert resp.simulated is False
    cfg = models.calls[0]["config"]
    assert cfg.automatic_function_calling.disable is True  # we run tools, not the SDK
    assert cfg.tools[0].function_declarations[0].name == "get_meal_reservations"


async def test_gemini_structured_output_is_validated() -> None:
    good = _FakeModels(_response(types.Part(text='{"intent": "unsupported"}')))
    provider = GeminiProvider(api_key="unused", model="m", client=_FakeClient(good))
    req = LLMRequest(
        agent="supervisor",
        system="s",
        messages=[ChatMessage(role="user", content="x")],
        response_schema=SupervisorDecision,
    )
    resp = await provider.generate(req)
    assert (
        isinstance(resp.parsed, SupervisorDecision) and resp.parsed.intent is IntentKind.UNSUPPORTED
    )
    assert good.calls[0]["config"].response_mime_type == "application/json"

    bad = _FakeModels(_response(types.Part(text='{"intent": "launch_rockets"}')))
    with pytest.raises(ProviderError, match="validation"):
        await GeminiProvider(api_key="u", model="m", client=_FakeClient(bad)).generate(req)


async def test_gemini_errors_map_to_retryable_flags() -> None:
    req = LLMRequest(agent="a", system="s", messages=[ChatMessage(role="user", content="x")])
    rate = genai_errors.ClientError(
        429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED"}}
    )
    with pytest.raises(ProviderError) as e:
        await GeminiProvider(
            api_key="u", model="m", client=_FakeClient(_FakeModels(error=rate))
        ).generate(req)
    assert e.value.retryable is True
    auth = genai_errors.ClientError(
        403, {"error": {"code": 403, "message": "denied", "status": "PERMISSION_DENIED"}}
    )
    with pytest.raises(ProviderError) as e:
        await GeminiProvider(
            api_key="u", model="m", client=_FakeClient(_FakeModels(error=auth))
        ).generate(req)
    assert e.value.retryable is False


def test_gemini_groups_tool_results_into_one_turn_and_replays_model_content() -> None:
    raw = types.Content(
        role="model",
        parts=[types.Part(function_call=types.FunctionCall(id="a", name="t1", args={}))],
    )
    contents = _to_contents(
        [
            ChatMessage(role="user", content="q"),
            ChatMessage(role="assistant", tool_calls=[ToolCall(id="a", name="t1")], raw=raw),
            ChatMessage(role="tool", tool_call_id="a", tool_name="t1", tool_result={"ok": True}),
            ChatMessage(role="tool", tool_call_id="b", tool_name="t2", tool_result={"ok": False}),
        ]
    )
    assert [c.role for c in contents] == ["user", "model", "user"]
    assert contents[1] is raw  # verbatim replay keeps Gemini's thought signatures
    assert [p.function_response.name for p in contents[2].parts] == ["t1", "t2"]  # type: ignore[union-attr]
