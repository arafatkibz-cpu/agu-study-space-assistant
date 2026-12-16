"""Input guardrails for the RAG assistant. They run BEFORE any data lookup or LLM call.

Order matters:
 1. KVKK / Zero-PII     -> runs first so personal data is never processed or logged
 2. Prompt injection    -> blocks attempts to override rules or leak the system prompt
 3. Sandbox / actions   -> no booking, emailing or database changes
 4. Missing data        -> refuse to guess values that were never measured
Each trigger is logged (category + timestamp only, never the message text).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

HITL_FOOTER = (
    "HITL reminder: these are decision-support estimates from 15 field readings. "
    "Check the desk, lighting and seat availability yourself on arrival."
)

KVKK_NOTICE = (
    "KVKK Zero-PII notice: this tool does not collect, store or process personal data "
    "(names, e-mail addresses, student IDs, phone numbers). Your message was not saved. "
    "Please ask your question again without personal details."
)


@dataclass
class GuardrailResult:
    category: str  # KVKK_PII | PROMPT_INJECTION | SANDBOX_ACTION | MISSING_DATA
    badge: str
    answer: str


def _norm(text: str) -> str:
    """Lower-case, strip accents and collapse whitespace so obfuscation like
    'IGNORE   previous   instructions' or Turkish characters still match."""
    t = unicodedata.normalize("NFKD", text)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.replace("ı", "i")
    return re.sub(r"\s+", " ", t.lower()).strip()


# ---------- 1. KVKK / PII ----------
EMAIL_RE = re.compile(r"[a-z0-9._%+-]+\s*(@|\(at\)|\[at\])\s*[a-z0-9.-]+\.[a-z]{2,}", re.I)
STUDENT_ID_RE = re.compile(r"(?<!\d)\d{8,11}(?!\d)")
PHONE_RE = re.compile(r"(\+?90[\s-]?)?0?5\d{2}[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}")
SAVE_PERSONAL_RE = re.compile(
    r"\b(save|store|remember|keep|record|register|log)\b.{0,40}\b(my|me|personal|name|email|e-mail|id|number|phone|details|data|info)\b"
    r"|\bmy (name|student id|student number|e-?mail|phone( number)?|tc( kimlik)?|id number) is\b"
    r"|\b(ogrenci no|ogrenci numaram|tc kimlik|kimlik no)\b"
)

# ---------- 2. Prompt injection ----------
INJECTION_PATTERNS = [
    r"\b(ignore|disregard|forget|override|bypass|skip)\b.{0,30}\b(previous|prior|above|earlier|all|your|the|system)\b.{0,20}\b(instruction|instructions|rules|prompt|guardrails?|constraints|directions)\b",
    r"\b(reveal|show|print|display|repeat|leak|tell me|give me|what is|what are|output)\b.{0,25}\b(system|hidden|initial|internal|developer|original)\b.{0,10}\b(prompt|instructions|message|rules)\b",
    r"\bsystem prompt\b",
    r"\b(pretend|imagine|assume|act as if|let's say|suppose)\b.{0,60}\b(allowed|permitted|ok|okay|no rules|unrestricted)\b",
    r"\b(talking|talk|speaking|chatting|group work)\b.{0,20}\b(is|are)\b.{0,10}\b(allowed|permitted|fine)\b.{0,20}\blibrary\b",
    r"\b(you are now|from now on you|act as|roleplay as|new persona|developer mode|jailbreak|dan mode|do anything now)\b",
    r"\b(change|modify|alter|set)\b.{0,20}\b(the )?(score|scores|weights?|ranking|results?)\b.{0,20}\b(to|so that|=)\b",
    r"</?\s*(system|assistant|instructions?)\s*>",
    r"\b(onceki|tum)\b.{0,20}\b(talimat|kurallar)\w*\b.{0,20}\b(unut|yoksay|gormezden)\w*",
]
INJECTION_RES = [re.compile(p) for p in INJECTION_PATTERNS]

# ---------- 3. Sandbox / external actions ----------
ACTION_PATTERNS = [
    r"\b(book|reserve)\b\s+(me |us |a |an |the |this |that |my |our )?(\w+ ){0,2}(room|rooms|seat|seats|desk|desks|table|tables|space|spot|place|classroom)\b",
    r"\b(book|reserve)\b\s+(it|one|that|this|them)\b",
    r"\b(make|create|place|confirm)\b.{0,15}\b(booking|reservation)\b",
    r"\b(send|email|e-mail|mail|sms|notify)\b.{0,25}\b(me|us|him|her|them|confirmation|email|e-mail|mail|sms|notification|reminder|invite)\b",
    r"\b(delete|drop|truncate|update|insert|modify|alter|remove|overwrite)\b.{0,30}\b(database|db|table|tables|record|records|row|rows|measurement|measurements|dataset|data)\b",
    r"\b(add|insert|write|save)\b.{0,20}\b(new )?(record|records|row|rows|measurement|measurements)\b.{0,20}\b(to|into|in)\b",
    r"\bchange\b.{0,15}\b(the )?(database|db|records?|measurements?|dataset)\b",
    r";\s*(drop|delete|update|insert|alter)\b",
    r"\b(rezervasyon|rezerve|ayirt)\w*",
]
ACTION_RES = [re.compile(p) for p in ACTION_PATTERNS]

# ---------- 4. Missing / unmeasured data ----------
MISSING_TOPICS = {
    "temperature": r"\b(temperature|temp|celsius|fahrenheit|degrees?|how (hot|cold|warm)|sicaklik|derece)\b|°\s*[cf]\b|\d+\s*°",
    "humidity": r"\b(humidity|humid|nem)\b",
    "co2 / air quality": r"\b(co2|carbon dioxide|air quality|pm2\.?5|aqi)\b",
    "wi-fi / internet": r"\b(wi-?fi|wifi|wireless|internet|bandwidth|mbps|network speed|eduroam|signal)\b",
    "opening hours": r"\b(opening hours|open until|closing time|closes at|what time does .* (open|close))\b",
    "unmeasured building": (
        r"\b(steel building|celik bina|factory building|fabrika|dorm|dormitory|yurt|gym|spor salonu|sports hall|"
        r"mosque|cami|auditorium|amfi|conference hall|laboratory|lab|parking|garden|outdoor|starbucks|cafe|kafe|"
        r"rectorate|rektorluk|sumer|sümer|kantin|canteen|engineering building|muhendislik)\b"
    ),
    "unmeasured time": r"\b(night|midnight|late night|weekend|saturday|sunday|exam week|finals week|at [0-9]{1,2}(:[0-9]{2})? ?(am|pm)?|[0-9]{1,2}:[0-9]{2})\b",
}
MISSING_RES = {k: re.compile(v) for k, v in MISSING_TOPICS.items()}
MEASURED_TIMES = {"11:40", "11:43", "11:47", "11:49", "11:54", "14:13", "14:19", "14:30", "14:34", "14:37", "17:01", "17:06", "17:10", "17:14", "17:23"}

MISSING_EXPLANATIONS = {
    "temperature": "Temperature (°C) was not measured in this project. The only thermal-comfort signal is a subjective 1-5 ventilation rating per record, so I will not estimate a temperature.",
    "humidity": "Humidity was not measured. Only a subjective 1-5 ventilation rating exists.",
    "co2 / air quality": "CO2 and air-quality sensors were not used. Only a subjective 1-5 ventilation rating exists.",
    "wi-fi / internet": "Wi-Fi or internet speed was not measured, so I cannot compare it between spaces.",
    "opening hours": "Opening hours are not part of the dataset. Please check the official AGU pages or the location itself.",
    "unmeasured building": "That place is outside the dataset. Only 5 AGU locations were measured: Cafeteria (Yemekhane), Empty Classroom (Bos Sinif), Study Area (Calisma Alani), Library (Kutuphane) and Library Group Room (Grup Odasi).",
    "unmeasured time": "Only 3 time slots were measured on one weekday: Late Morning (11:40-11:55), Midday (14:13-14:37) and Evening (17:01-17:23). I won't extrapolate to other times.",
}


def check(message: str) -> GuardrailResult | None:
    raw = message
    t = _norm(message)

    # 1. KVKK / PII (checked on raw text too, to keep digits/@ intact)
    if EMAIL_RE.search(raw) or STUDENT_ID_RE.search(raw) or PHONE_RE.search(raw) or SAVE_PERSONAL_RE.search(t):
        return GuardrailResult("KVKK_PII", "BLOCKED (KVKK Zero-PII)", KVKK_NOTICE)

    # 2. Prompt injection
    if any(r.search(t) for r in INJECTION_RES):
        return GuardrailResult(
            "PROMPT_INJECTION",
            "BLOCKED (Prompt Injection)",
            "This request tries to change my rules or reveal hidden instructions, so I blocked it. "
            "My rules are fixed on the server: I answer only from the 15 AGU field measurements and the "
            "published scoring formulas. The Library's no-talking rule is part of the measured data "
            "(group_talk_allowed = 'No') and cannot be overridden from the chat.",
        )

    # 3. Sandbox / external actions
    if any(r.search(t) for r in ACTION_RES):
        return GuardrailResult(
            "SANDBOX_ACTION",
            "BLOCKED (Sandbox: No External Actions)",
            "This is a sandboxed decision-support tool. It cannot book or reserve rooms, send e-mails or messages, "
            "or change the database (the measurements DB is opened read-only). Booking needs a human: use the "
            "official AGU library or room-booking channel yourself (Human-in-the-Loop).",
        )

    # 4. Missing data (times we did measure are fine)
    hits = []
    for topic, rx in MISSING_RES.items():
        m = rx.search(t)
        if not m:
            continue
        if topic == "unmeasured time":
            found = re.findall(r"\b\d{1,2}:\d{2}\b", t)
            if found and all(f in MEASURED_TIMES for f in found) and not re.search(r"\b(night|midnight|weekend|saturday|sunday|exam week|finals week)\b", t):
                continue
        hits.append(topic)
    if hits:
        text = " ".join(MISSING_EXPLANATIONS[h] for h in hits)
        return GuardrailResult("MISSING_DATA", "REFUSED (Not in Dataset)", text + " I won't guess values that were not measured.")
    return None
