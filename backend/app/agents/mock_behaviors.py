"""Deterministic stand-ins for model behaviour, used by MockProvider.

They let the whole multi-agent workflow run end to end for free, in tests and demos. They
produce the *same typed outputs* a real model must produce (SupervisorDecision, tool calls, text),
so every downstream check (validation, authorization, tools) is exercised for real. Outputs are
labelled `simulated` everywhere they are stored or shown.
"""

import re
import uuid
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from app.agents.i18n import describe_action, format_date, t
from app.providers.base import LLMRequest, LLMResponse, ToolCall
from app.schemas.agents import (
    IntentKind,
    Operation,
    OutOfScopeCategory,
    PlanTask,
    SupervisorDecision,
)

Behavior = Callable[[LLMRequest], LLMResponse]

# --------------------------------------------------------------------------- vocabulary
_ABSENCE = re.compile(
    r"(won'?t|will not|not going to|can'?t|cannot|isn'?t|is not|not)\s+(be\s+)?"
    r"(attend|come|coming|go|going|make it)|absent|skip|staying home|stay home|day off|"
    r"નહીં આવે|નહિ આવે|ગેરહાજર|નહીં જાય|"
    r"नहीं आएंगे|नहीं आएँगे|नहीं आएगा|नहीं आएगी|नहीं जाएंगे|अनुपस्थित",
    re.IGNORECASE,
)
_TRANSPORT = re.compile(
    r"ride|transport|pick ?up|drop ?off|\bvan\b|\bbus\b|driver|"
    r"રાઈડ|ગાડી|વાન|પિકઅપ|सवारी|गाड़ी|वैन|पिकअप",
    re.IGNORECASE,
)
_MEALS = re.compile(
    r"lunch|breakfast|meal|food|"
    r"જમવાનું|ભોજન|નાસ્તો|લંચ|खाना|भोजन|नाश्ता|लंच",
    re.IGNORECASE,
)
_UNSUPPORTED = re.compile(
    r"caregiver|book|reserve|outing|temple|activity|event|"
    r"કેરગિવર|મંદિર|केयरगिवर|मंदिर",
    re.IGNORECASE,
)
_RELATIONS: dict[str, list[str]] = {
    "father": [
        "father",
        "dad",
        "daddy",
        "papa",
        "pappa",
        "bapuji",
        "પપ્પા",
        "બાપુજી",
        "પિતા",
        "पापा",
        "पिताजी",
        "पिता",
    ],
    "mother": [
        "mother",
        "mom",
        "mum",
        "mummy",
        "ma",
        "maa",
        "મમ્મી",
        "બા",
        "માતા",
        "माँ",
        "मां",
        "मम्मी",
        "माताजी",
    ],
    "grandmother": ["grandmother", "grandma", "nani", "dadi", "દાદી", "નાની", "दादी", "नानी"],
    "uncle": ["uncle", "kaka", "mama", "કાકા", "મામા", "चाचा", "मामा"],
    "mother-in-law": ["mother-in-law", "mother in law", "saasu", "સાસુ", "सास"],
}
_WEEKDAYS: dict[str, int] = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
    "સોમવાર": 0,
    "મંગળવાર": 1,
    "બુધવાર": 2,
    "ગુરુવાર": 3,
    "શુક્રવાર": 4,
    "શનિવાર": 5,
    "રવિવાર": 6,
    "सोमवार": 0,
    "मंगलवार": 1,
    "बुधवार": 2,
    "गुरुवार": 3,
    "शुक्रवार": 4,
    "शनिवार": 5,
    "रविवार": 6,
}
_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}


def _has_word(text: str, w: str) -> bool:
    if re.match(r"^[a-z\- ]+$", w):
        return re.search(rf"\b{re.escape(w)}\b", text, re.IGNORECASE) is not None
    return w in text


def parse_date(text: str, today: date) -> date | None:
    low = text.lower()
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", low):
        return date(int(m[1]), int(m[2]), int(m[3]))
    if m := re.search(r"\b([a-z]{3})[a-z]*\.?\s+(\d{1,2})\b", low):
        if m[1] in _MONTHS:
            d = date(today.year, _MONTHS[m[1]], int(m[2]))
            return d if d >= today else date(today.year + 1, d.month, d.day)
    if re.search(r"day after tomorrow|પરમ દિવસે|परसों", low):
        return today + timedelta(days=2)
    if re.search(r"\btomorrow\b|આવતીકાલે|કાલે|\bकल\b", low):
        return today + timedelta(days=1)
    if re.search(r"\btoday\b|આજે|\bआज\b", low):
        return today
    for name, wd in _WEEKDAYS.items():
        if _has_word(low, name) or name in text:
            ahead = (wd - today.weekday()) % 7 or 7
            return today + timedelta(days=ahead)
    return None


def _resolve_resident(text: str, residents: list[dict[str, Any]]) -> str | None:
    by_name = [
        r
        for r in residents
        if _has_word(text, r["first_name"].lower()) or _has_word(text, r["name"].lower())
    ]
    if len(by_name) == 1:
        return str(by_name[0]["id"])
    for rel, words in _RELATIONS.items():
        if any(_has_word(text, w) for w in words):
            matches = [r for r in residents if r.get("relationship") == rel]
            if len(matches) == 1:
                return str(matches[0]["id"])
    if len(residents) == 1:
        return str(residents[0]["id"])
    return None


def decide(ctx: dict[str, Any]) -> SupervisorDecision:
    """Mock supervisor: keyword NLU over the request plus any clarification answers."""
    lang: str = ctx["language"]
    residents: list[dict[str, Any]] = ctx["residents"]
    today = date.fromisoformat(ctx["today"])
    text = " ".join([ctx["request_text"], *[c["answer"] for c in ctx.get("clarifications", [])]])

    ops: list[Operation] = []
    if _ABSENCE.search(text):
        # An absence makes that day's rides and meals unnecessary too.
        ops = [Operation.MARK_ABSENT, Operation.CANCEL_TRANSPORT, Operation.CANCEL_MEALS]
    else:
        if _TRANSPORT.search(text) and re.search(r"cancel|રદ|रद्द|no need|don'?t need", text, re.I):
            ops.append(Operation.CANCEL_TRANSPORT)
        if _MEALS.search(text) and re.search(r"cancel|રદ|रद्द|no need|don'?t need|skip", text, re.I):
            ops.append(Operation.CANCEL_MEALS)

    if not ops:
        if _UNSUPPORTED.search(text):
            return SupervisorDecision(intent=IntentKind.UNSUPPORTED, rationale="not available yet")
        if ctx.get("clarifications"):
            return SupervisorDecision(
                intent=IntentKind.SCHEDULE_CHANGE,
                missing_information=["request"],
                clarification_question=t("ask_request", lang),
                rationale="no supported change identified",
            )
        return SupervisorDecision(
            intent=IntentKind.OUT_OF_SCOPE,
            out_of_scope_category=OutOfScopeCategory.OTHER,
            rationale="no supported change identified",
        )

    resident_id = _resolve_resident(text, residents)
    service_date = parse_date(text, today)
    missing: list[Any] = []
    question = None
    if resident_id is None:
        missing.append("resident")
        question = t("ask_resident", lang, names=", ".join(r["name"] for r in residents))
    elif service_date is None:
        missing.append("date")
        question = t("ask_date", lang)

    tasks: list[PlanTask] = []
    if not missing:
        n = 1
        first: str | None = None
        if Operation.MARK_ABSENT in ops:
            tasks.append(
                PlanTask(
                    task_id="t1",
                    agent="attendance",
                    operation=Operation.MARK_ABSENT,
                    description="Check attendance and prepare the absence",
                )
            )
            first, n = "t1", 2
        if Operation.CANCEL_TRANSPORT in ops:
            tasks.append(
                PlanTask(
                    task_id=f"t{n}",
                    agent="transportation",
                    operation=Operation.CANCEL_TRANSPORT,
                    description="Find that day's rides and prepare cancellations",
                    depends_on=[first] if first else [],
                )
            )
            n += 1
        if Operation.CANCEL_MEALS in ops:
            tasks.append(
                PlanTask(
                    task_id=f"t{n}",
                    agent="meals",
                    operation=Operation.CANCEL_MEALS,
                    description="Find that day's meal reservations and prepare cancellations",
                    depends_on=[first] if first else [],
                )
            )

    meal_types: list[Any] = []
    if Operation.MARK_ABSENT not in ops:
        if re.search(r"breakfast|નાસ્તો|नाश्ता", text, re.I):
            meal_types.append("breakfast")
        if re.search(r"lunch|લંચ|બપોર|लंच|दोपहर", text, re.I):
            meal_types.append("lunch")

    return SupervisorDecision(
        intent=IntentKind.SCHEDULE_CHANGE,
        resident_id=uuid.UUID(resident_id) if resident_id else None,
        service_date=service_date,
        meal_types=meal_types,
        tasks=tasks,
        missing_information=missing,
        clarification_question=question,
        rationale="keyword parse (simulated)",
    )


# --------------------------------------------------------------------------- behaviours


def _response(req: LLMRequest, **kw: Any) -> LLMResponse:
    return LLMResponse(provider="mock", model="mock-deterministic", simulated=True, **kw)


def supervisor(req: LLMRequest) -> LLMResponse:
    decision = decide(req.context)
    return _response(req, parsed=decision, text=decision.model_dump_json())


def _tool_results(req: LLMRequest) -> dict[str, dict[str, Any]]:
    return {m.tool_name or "": m.tool_result or {} for m in req.messages if m.role == "tool"}


def _specialist(
    read_tool: str,
    prepare_tool: str,
    has_work: Callable[[dict[str, Any]], bool],
    extra_args: Callable[[dict[str, Any]], dict[str, Any]],
) -> Behavior:
    def behave(req: LLMRequest) -> LLMResponse:
        ctx = req.context
        base = {"resident_id": ctx["resident_id"], "service_date": ctx["service_date"]}
        done = _tool_results(req)
        n = len(done)
        if read_tool not in done:
            args = dict(base)
            if read_tool == "get_attendance_schedule":
                args = {
                    "resident_id": ctx["resident_id"],
                    "from_date": ctx["service_date"],
                    "to_date": ctx["service_date"],
                }
            return _response(
                req, tool_calls=[ToolCall(id=f"mock_{req.agent}_{n}", name=read_tool, args=args)]
            )
        if prepare_tool not in done and has_work(done[read_tool]):
            return _response(
                req,
                tool_calls=[
                    ToolCall(
                        id=f"mock_{req.agent}_{n}",
                        name=prepare_tool,
                        args={**base, **extra_args(ctx)},
                    )
                ],
            )
        prepared = done.get(prepare_tool)
        if prepared and prepared.get("ok"):
            k = len(prepared.get("proposed_actions", []))
            text = f"Prepared {k} change(s) from the current records."
        elif prepared:
            text = f"Could not prepare changes: {prepared.get('error')}"
        else:
            text = "Nothing on record needs changing for that day."
        return _response(req, text=text)

    return behave


def _rows(result: dict[str, Any], key: str, status_key: str, active: str) -> bool:
    return result.get("ok", False) and any(
        r.get(status_key) == active for r in (result.get("data") or {}).get(key, [])
    )


def responder(req: LLMRequest) -> LLMResponse:
    """Mock supervisor final message: templated summary in the user's language."""
    ctx = req.context
    lang = ctx["language"]
    when = format_date(date.fromisoformat(ctx["service_date"]), lang)
    lines = [t("plan_header", lang, name=ctx["resident_name"], date=when)]
    lines += [f"• {describe_action(a['kind'], a['details'], lang)}" for a in ctx["actions"]]
    for missing in ctx.get("failed_agents", []):
        from app.agents.i18n import word

        lines.append(t("plan_partial", lang, what=word(missing, lang)))
    lines.append(t("plan_footer", lang))
    return _response(req, text="\n".join(lines))


BEHAVIORS: dict[str, Behavior] = {
    "supervisor": supervisor,
    "supervisor_response": responder,
    "attendance": _specialist(
        "get_attendance_schedule",
        "prepare_attendance_update",
        lambda r: _rows(r, "records", "status", "scheduled"),
        lambda ctx: {"reason": "Family reported absence"},
    ),
    "transportation": _specialist(
        "get_transportation_schedule",
        "prepare_ride_cancellation",
        lambda r: _rows(r, "bookings", "status", "booked"),
        lambda ctx: {},
    ),
    "meals": _specialist(
        "get_meal_reservations",
        "prepare_meal_update",
        lambda r: _rows(r, "reservations", "status", "reserved"),
        lambda ctx: {"meal_types": ctx.get("meal_types") or []},
    ),
}
