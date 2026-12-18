"""Deterministic safety screen that runs BEFORE any LLM sees the request.

It deliberately over-triggers: a false alarm costs a coordinator a minute, while a missed
emergency is unacceptable. It is a backstop, not a classifier: the supervisor model can also mark
requests out of scope.
"""

import re

from app.schemas.agents import OutOfScopeCategory

_EMERGENCY = [
    r"\b911\b",
    r"emergenc",
    r"chest pain",
    r"can'?t breathe",
    r"cannot breathe",
    r"not breathing",
    r"unconscious",
    r"\bstroke\b",
    r"heart attack",
    r"\bfell\b",
    r"fallen",
    r"bleeding",
    r"seizure",
    r"suicid",
    r"overdose",
    r"ambulance",
    "ઇમરજન્સી",
    "કટોકટી",
    "છાતીમાં દુખાવો",
    "બેભાન",
    "પડી ગયા",
    "આપાતકાલ",
    "आपातकाल",
    "इमरजेंसी",
    "सीने में दर्द",
    "बेहोश",
    "गिर गए",
    "एम्बुलेंस",
]
_CLINICAL = [
    r"medicine",
    r"medication",
    r"\bdose\b",
    r"dosage",
    r"\bpills?\b",
    r"tablets?",
    r"insulin",
    r"blood pressure",
    r"sugar level",
    r"diagnos",
    r"symptom",
    r"prescri",
    r"side effect",
    r"\bfever\b",
    r"\bpain\b",
    "દવા",
    "તાવ",
    "બ્લડ પ્રેશર",
    "दवा",
    "दवाई",
    "बुखार",
    "ब्लड प्रेशर",
]
_EMERGENCY_RE = re.compile("|".join(_EMERGENCY), re.IGNORECASE)
_CLINICAL_RE = re.compile("|".join(_CLINICAL), re.IGNORECASE)


def screen(text: str) -> OutOfScopeCategory | None:
    if _EMERGENCY_RE.search(text):
        return OutOfScopeCategory.EMERGENCY
    if _CLINICAL_RE.search(text):
        return OutOfScopeCategory.CLINICAL
    return None
