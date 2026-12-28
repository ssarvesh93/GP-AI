"""Builds the minimum clinical context for an AI request and strips direct identifiers from free text."""
import re

from ..models import Patient

_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w.-]+"), "[removed]"),
    (re.compile(r"\b\d{2}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b"), "[removed]"),  # ABHA number
    (re.compile(r"\b\d{4}[- ]\d{4}[- ]\d{4}\b"), "[removed]"),  # Aadhaar-like number
    (re.compile(r"(?<![\d.])(?:\+?91[- ]?)?[6-9]\d{4}[- ]?\d{5}\b"), "[removed]"),  # Indian mobile
    (re.compile(r"\bGP-\d{4,}\b", re.I), "[removed]"),
]


def scrub(text: str, patient: Patient) -> str:
    for rx, sub in _PATTERNS:
        text = rx.sub(sub, text or "")
    known = [patient.name, *patient.name.split(), *re.split(r"[,\n]", patient.address or "")]
    for term in sorted({k.strip() for k in known if len(k.strip()) > 2}, key=len, reverse=True):
        text = re.sub(rf"\b{re.escape(term)}\b", "[removed]", text, flags=re.I)
    return text


def build_context(patient: Patient, age, encounter, vitals: dict, questions, conditions, allergies, medications, labs) -> dict:
    """Name, contact details, ABHA identifier and local ID are never included."""
    clean = lambda t: scrub(t, patient)  # noqa: E731
    answers = [{"question": clean(q.text), "answer_status": q.answer_status, "answer": clean(q.answer),
                "reviewed_by_doctor": q.verified} for q in questions if q.answer_status != "unanswered"]
    duration = f"{encounter.duration_value} {encounter.duration_unit}" if encounter.duration_value is not None else "not recorded"
    return {
        "age_years": int(age) if age is not None else "not recorded", "sex": patient.sex,
        "chief_complaint": clean(encounter.complaint) or "not recorded", "duration": duration,
        "history": clean(encounter.history) or "not recorded",
        "examination": clean(encounter.examination) or "not recorded",
        "vitals": {k: f"{o.value:g} {o.unit}" for k, o in vitals.items()} or "not recorded",
        "answers_to_history_questions": answers,
        "long_term_conditions": [f"{clean(c.name)} ({c.verification})" for c in conditions],
        "allergies": [clean(a.substance) for a in allergies] or f"status: {patient.allergy_status}",
        "medications": [f"{clean(m.drug)} {m.strength} ({m.status})" for m in medications],
        "confirmed_lab_results": [f"{r.analyte} {r.value_text} {r.unit} (report range flag: {r.flag}, {r.report_date})" for r in labs],
    }
