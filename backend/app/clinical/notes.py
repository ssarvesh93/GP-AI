"""Drafts the SOAP note and patient instructions from recorded data only.

Template-based on purpose: nothing can appear in a note that was not recorded, and anything missing says so.
"""
from datetime import date

from ..models import HEARD
from ..schemas import VITAL_LABELS, VITALS

NOT_RECORDED = "Not recorded"
ANSWERS = {"declined": "patient declined to answer", "unknown": "patient does not know", "negative": "No"}
SEX = {"male": "man", "female": "woman"}


def _bullets(items) -> str:
    return "\n".join(f"- {i}" for i in items)


def medicine_line(o) -> str:
    return ", ".join(x for x in [f"{o.drug} {o.strength}".strip(), o.dose, o.route, o.frequency,
                                 f"for {o.duration}" if o.duration else ""] if x)


def soap(patient, age, enc, vitals, questions, conditions, allergies, medications, labs, orders, suggestions, reports=()) -> dict[str, str]:
    who = f"{int(age)}-year-old {SEX.get(patient.sex, 'patient')}" if age is not None else "Patient, age not recorded"
    duration = f" for {enc.duration_value} {enc.duration_unit}" if enc.duration_value is not None else " (duration not recorded)"
    complaint = enc.complaint.strip() or "no complaint recorded"
    if complaint[1:2].islower():  # keep abbreviations such as "UTI" as written
        complaint = complaint[0].lower() + complaint[1:]
    subj = [f"{who} presenting with {complaint}{duration}.",
            enc.history.strip() or "History: not recorded."]
    answered = [q for q in questions if q.status == "authorized" and q.answer_status != "unanswered"]
    if confirmed := [q for q in answered if q.verified]:
        subj.append("Answers reviewed by the doctor:\n" + _bullets(
            f"{q.text} {ANSWERS.get(q.answer_status, '')}{': ' if q.answer_status == 'negative' and q.answer else ''}{q.answer}".strip()
            for q in confirmed))
    if unreviewed := [q for q in answered if not q.verified]:
        subj.append(f"Not included: {len(unreviewed)} patient answer(s) that have not been reviewed.")
    subj.append("Long-term conditions: " + (", ".join(
        c.name + (" (unverified)" if c.verification == "unverified" else "") for c in conditions) or "none recorded"))
    allergy = ", ".join(a.substance + (f" ({a.reaction})" if a.reaction else "") for a in allergies)
    subj.append("Allergies: " + (allergy or ("no known allergies" if patient.allergy_status == "none_known" else "not asked or not recorded")))
    subj.append("Current medicines: " + (", ".join(
        f"{m.drug} {m.strength}".strip() + (" (unverified)" if m.status == "unverified" else "") for m in medications) or "none recorded"))

    obj = []
    v = {k: o.value for k, o in vitals.items()}
    if "systolic" in v or "diastolic" in v:
        obj.append(f"Blood pressure: {v.get('systolic', 0):g}/{v.get('diastolic', 0):g} mmHg" if {"systolic", "diastolic"} <= v.keys()
                   else "Blood pressure: incomplete reading")
    else:
        obj.append("Blood pressure: not recorded")
    for k in ("pulse", "temperature", "resp_rate", "spo2", "weight", "glucose"):
        if k in v:
            obj.append(f"{VITAL_LABELS[k]}: {v[k]:g} {VITALS[k][0]}")
        elif k not in ("weight", "glucose"):
            obj.append(f"{VITAL_LABELS[k]}: not recorded")
    if heard := [VITAL_LABELS[k] for k, o in vitals.items() if o.source == HEARD]:
        obj.append(f"Heard in the conversation and saved by the doctor: {', '.join(heard)}")
    objective = _bullets(obj) + "\n\nExamination: " + (enc.examination.strip() or "not recorded")
    if labs:
        marks = {"high": ", above report range", "low": ", below report range"}
        objective += "\n\nReviewed results:\n" + _bullets(
            f"{r.analyte}: {r.value_text} {r.unit}{marks.get(r.flag, '')} ({r.report_date or 'date not recorded'})" for r in labs)

    if reports:
        objective += "\n\nReports read by software and checked by the doctor:\n" + _bullets(
            f"{d.report_date or 'Date not recorded'}: {d.analysis['summary']}" for d in reports)

    assess = ["Working diagnosis (doctor): " + (enc.assessment.strip() or "not recorded")]
    chosen = [s for s in suggestions if s.kind == "differential" and s.action in ("accepted", "modified")]
    if chosen:
        assess.append("Also considered (suggested by software, accepted by the doctor):\n" + _bullets(
            s.modified_text or s.content["condition"] for s in chosen))

    plan = [enc.plan.strip() or "Plan: not recorded."]
    plan.append("Investigations: " + (enc.investigations_ordered.strip() or "none ordered"))
    plan.append("Medicines:\n" + _bullets(medicine_line(o) + (f". {o.instructions}" if o.instructions else "") for o in orders)
                if orders else "Medicines: none prescribed")
    plan.append("Follow-up: " + (_day(enc.follow_up_date) if enc.follow_up_date else "no date set")
                + (f". {enc.follow_up_note.strip()}" if enc.follow_up_note.strip() else ""))
    return {"subjective": "\n\n".join(subj), "objective": objective, "assessment": "\n\n".join(assess), "plan": "\n\n".join(plan)}


def _day(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def instructions(enc, orders) -> dict[str, str]:
    follow = f"Please come back on {_day(enc.follow_up_date)}." if enc.follow_up_date else "Your doctor has not set a follow-up date."
    if enc.follow_up_note.strip():
        follow += " " + enc.follow_up_note.strip()
    return {
        "summary": f"You were seen for: {enc.complaint.strip() or NOT_RECORDED}.\nYour doctor's assessment: {enc.assessment.strip() or NOT_RECORDED}.",
        "what_to_do": enc.plan.strip() or NOT_RECORDED,
        "tests": enc.investigations_ordered.strip() or "No tests were ordered.",
        "medicines": "\n".join(medicine_line(o) + (f". {o.instructions}" if o.instructions else "") for o in orders) or "No medicines were prescribed.",
        "when_to_seek_help": "",  # left empty: warning signs must come from the doctor
        "follow_up": follow,
    }
