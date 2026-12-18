"""User-facing text in English, Gujarati and Hindi.

Safety-relevant messages (emergency, clinical handoff, access problems) are fixed templates, never
LLM-generated: they must say exactly the right thing every time. The mock provider also uses these
templates for plan summaries so demos read naturally in all three languages.
"""

import re
from datetime import date
from typing import Any

Lang = str  # "en" | "gu" | "hi"

_GUJARATI = re.compile(r"[઀-૿]")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def detect_language(text: str, fallback: Lang) -> Lang:
    """Reply in the script the user wrote in; otherwise their saved preference."""
    if _GUJARATI.search(text):
        return "gu"
    if _DEVANAGARI.search(text):
        return "hi"
    return fallback if fallback in ("en", "gu", "hi") else "en"


T: dict[str, dict[Lang, str]] = {
    "emergency": {
        "en": "If this is an emergency, call 911 now. I can't handle emergencies, so I've also "
        "flagged this conversation for a care coordinator.",
        "gu": "જો આ કટોકટી હોય, તો હમણાં જ 911 પર કૉલ કરો. હું કટોકટી સંભાળી શકતો નથી, તેથી મેં "
        "આ વાતચીત કેર કોઓર્ડિનેટરને પણ મોકલી છે.",
        "hi": "अगर यह आपातकाल है, तो अभी 911 पर कॉल करें। मैं आपातकालीन स्थिति नहीं संभाल सकता, "
        "इसलिए मैंने यह बातचीत केयर कोऑर्डिनेटर को भी भेज दी है।",
    },
    "clinical": {
        "en": "I can't give medical advice. I've passed your question to a care coordinator, who "
        "will follow up with you. If symptoms are severe, call 911.",
        "gu": "હું તબીબી સલાહ આપી શકતો નથી. મેં તમારો પ્રશ્ન કેર કોઓર્ડિનેટરને મોકલ્યો છે, જે તમારો "
        "સંપર્ક કરશે. જો લક્ષણો ગંભીર હોય, તો 911 પર કૉલ કરો.",
        "hi": "मैं चिकित्सा सलाह नहीं दे सकता। मैंने आपका प्रश्न केयर कोऑर्डिनेटर को भेज दिया है, जो "
        "आपसे संपर्क करेंगे। अगर लक्षण गंभीर हों, तो 911 पर कॉल करें।",
    },
    "other_scope": {
        "en": "I can help with day-care attendance, rides and meals for the residents on your "
        "account. For anything else, please contact a care coordinator.",
        "gu": "હું તમારા ખાતા પરના સભ્યો માટે ડે કેર હાજરી, રાઈડ અને ભોજનમાં મદદ કરી શકું છું. બીજી "
        "કોઈ બાબત માટે કૃપા કરીને કેર કોઓર્ડિનેટરનો સંપર્ક કરો.",
        "hi": "मैं आपके खाते के सदस्यों के लिए डे केयर उपस्थिति, सवारी और भोजन में मदद कर सकता हूँ। "
        "किसी और बात के लिए कृपया केयर कोऑर्डिनेटर से संपर्क करें।",
    },
    "unsupported": {
        "en": "Right now I can handle day-care absences, ride cancellations and meal "
        "cancellations. Caregiver requests and activity bookings are coming soon; a care "
        "coordinator can help with those today.",
        "gu": "હાલમાં હું ડે કેર ગેરહાજરી, રાઈડ રદ કરવી અને ભોજન રદ કરવાનું સંભાળી શકું છું. "
        "કેરગિવર અને પ્રવૃત્તિ બુકિંગ ટૂંક સમયમાં આવશે; આજે તેના માટે કેર કોઓર્ડિનેટર મદદ કરી શકે છે.",
        "hi": "अभी मैं डे केयर अनुपस्थिति, सवारी रद्द करना और भोजन रद्द करना संभाल सकता हूँ। "
        "केयरगिवर और गतिविधि बुकिंग जल्द आ रही है; आज इसके लिए केयर कोऑर्डिनेटर मदद कर सकते हैं।",
    },
    "ask_resident": {
        "en": "Which resident is this about? You can choose: {names}.",
        "gu": "આ કયા સભ્ય વિશે છે? આમાંથી પસંદ કરો: {names}.",
        "hi": "यह किस सदस्य के बारे में है? इनमें से चुनें: {names}।",
    },
    "ask_date": {
        "en": 'Which date is this for? For example, "tomorrow" or "Friday".',
        "gu": 'આ કઈ તારીખ માટે છે? ઉદાહરણ તરીકે, "આવતીકાલે" અથવા "શુક્રવાર".',
        "hi": 'यह किस तारीख के लिए है? उदाहरण के लिए, "कल" या "शुक्रवार"।',
    },
    "ask_past_date": {
        "en": "That date has already passed. Which upcoming date did you mean?",
        "gu": "એ તારીખ વીતી ગઈ છે. તમે આવનારી કઈ તારીખની વાત કરો છો?",
        "hi": "वह तारीख बीत चुकी है। आप आने वाली किस तारीख की बात कर रहे हैं?",
    },
    "ask_request": {
        "en": "What would you like to change? For example: absent from day care, cancel the ride, "
        "or cancel lunch.",
        "gu": "તમે શું બદલવા માંગો છો? ઉદાહરણ: ડે કેરમાં ગેરહાજરી, રાઈડ રદ કરવી, અથવા બપોરનું ભોજન રદ કરવું.",
        "hi": "आप क्या बदलना चाहते हैं? उदाहरण: डे केयर से अनुपस्थिति, सवारी रद्द करना, या दोपहर का "
        "भोजन रद्द करना।",
    },
    "no_access": {
        "en": "I couldn't find that resident on your account, so I haven't made any changes.",
        "gu": "મને તમારા ખાતા પર એ સભ્ય મળ્યા નથી, તેથી મેં કોઈ ફેરફાર કર્યો નથી.",
        "hi": "मुझे आपके खाते पर वह सदस्य नहीं मिले, इसलिए मैंने कोई बदलाव नहीं किया है।",
    },
    "too_many_rounds": {
        "en": "I'm having trouble understanding the request, so I've passed it to a care "
        "coordinator who will contact you.",
        "gu": "મને વિનંતી સમજવામાં મુશ્કેલી પડે છે, તેથી મેં તે કેર કોઓર્ડિનેટરને મોકલી છે, જે તમારો સંપર્ક કરશે.",
        "hi": "मुझे अनुरोध समझने में कठिनाई हो रही है, इसलिए मैंने इसे केयर कोऑर्डिनेटर को भेज दिया है, "
        "जो आपसे संपर्क करेंगे।",
    },
    "failed": {
        "en": "Something went wrong while checking the schedule, so I haven't changed anything. "
        "A care coordinator has been notified.",
        "gu": "શેડ્યૂલ તપાસતી વખતે કંઈક ખોટું થયું, તેથી મેં કંઈ બદલ્યું નથી. કેર કોઓર્ડિનેટરને જાણ કરવામાં આવી છે.",
        "hi": "शेड्यूल जाँचते समय कुछ गलत हो गया, इसलिए मैंने कुछ नहीं बदला है। केयर कोऑर्डिनेटर को "
        "सूचित कर दिया गया है।",
    },
    "nothing_to_change": {
        "en": "{name} has nothing scheduled on {date} that needs changing, "
        "so no changes are needed.",
        "gu": "{name} માટે {date} ના રોજ બદલવા જેવું કંઈ નક્કી નથી, તેથી કોઈ ફેરફારની જરૂર નથી.",
        "hi": "{name} के लिए {date} को बदलने लायक कुछ तय नहीं है, इसलिए किसी बदलाव की ज़रूरत नहीं है।",
    },
    "plan_header": {
        "en": "Here's what I propose for {name} on {date}:",
        "gu": "{name} માટે {date} ના રોજ હું આ ફેરફારો સૂચવું છું:",
        "hi": "{name} के लिए {date} को मेरा प्रस्ताव है:",
    },
    "plan_footer": {
        "en": "Nothing has been changed yet. These changes need your approval first.",
        "gu": "હજુ સુધી કંઈ બદલાયું નથી. આ ફેરફારો માટે પહેલા તમારી મંજૂરી જરૂરી છે.",
        "hi": "अभी तक कुछ भी बदला नहीं गया है। इन बदलावों के लिए पहले आपकी स्वीकृति ज़रूरी है।",
    },
    "plan_partial": {
        "en": "Note: {what} could not be checked, so it is not included.",
        "gu": "નોંધ: {what} તપાસી શકાયું નથી, તેથી તે સામેલ નથી.",
        "hi": "ध्यान दें: {what} की जाँच नहीं हो सकी, इसलिए यह शामिल नहीं है।",
    },
}

_ACTION: dict[str, dict[Lang, str]] = {
    "attendance.mark_absent": {
        "en": "Mark absent from day care",
        "gu": "ડે કેરમાં ગેરહાજર નોંધવું",
        "hi": "डे केयर में अनुपस्थित दर्ज करना",
    },
    "transport.cancel_booking": {
        "en": "Cancel {direction} ride ({vehicle}, {time})",
        "gu": "{direction} રાઈડ રદ કરવી ({vehicle}, {time})",
        "hi": "{direction} की सवारी रद्द करना ({vehicle}, {time})",
    },
    "meal.cancel_reservation": {
        "en": "Cancel {meal}: {meal_name}",
        "gu": "{meal} રદ કરવું: {meal_name}",
        "hi": "{meal} रद्द करना: {meal_name}",
    },
}
_WORDS: dict[str, dict[Lang, str]] = {
    "pickup": {"en": "pickup", "gu": "લેવા આવવાની", "hi": "पिकअप"},
    "dropoff": {"en": "drop-off", "gu": "મૂકવા જવાની", "hi": "ड्रॉप-ऑफ़"},
    "breakfast": {"en": "breakfast", "gu": "નાસ્તો", "hi": "नाश्ता"},
    "lunch": {"en": "lunch", "gu": "બપોરનું ભોજન", "hi": "दोपहर का भोजन"},
    "attendance": {"en": "attendance", "gu": "હાજરી", "hi": "उपस्थिति"},
    "transportation": {"en": "transportation", "gu": "પરિવહન", "hi": "परिवहन"},
    "meals": {"en": "meals", "gu": "ભોજન", "hi": "भोजन"},
}


def t(key: str, lang: Lang, **kw: Any) -> str:
    table = T[key]
    return table.get(lang, table["en"]).format(**kw)


def word(key: str, lang: Lang) -> str:
    return _WORDS.get(key, {}).get(lang) or _WORDS.get(key, {}).get("en") or key


def format_date(d: date, lang: Lang) -> str:
    if lang == "en":
        return d.strftime("%A, %d %B %Y").replace(" 0", " ")
    return d.strftime("%d-%m-%Y")


def describe_action(kind: str, details: dict[str, Any], lang: Lang) -> str:
    template = _ACTION[kind].get(lang, _ACTION[kind]["en"])
    return template.format(
        direction=word(str(details.get("direction", "")), lang),
        vehicle=details.get("vehicle", ""),
        time=details.get("time", ""),
        meal=word(str(details.get("meal_type", "")), lang),
        meal_name=details.get("meal_name", ""),
    )
