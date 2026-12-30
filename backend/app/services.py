"""Shared clinical operations used by several routers."""
import json
from datetime import date

from fastapi import HTTPException
from sqlalchemy import inspect, select, update
from sqlalchemy.orm import Session

from .audit import record
from .clinical import consistency, dictation, interview, safety
from .crypto import sha256
from .db import utcnow
from .messaging import reminder_options
from .models import (HEARD, AIInteraction, Allergy, ClinicalNote, Condition, Document, Encounter, HistoryQuestion, LabResult,
                     Medication, MedicationCheck, MedicationOrder, Message, Observation, Patient, Recording, SafetyAlert, SafetyLimit,
                     Suggestion,                     User)
from .schemas import VITALS
from .security import Current, get_or_404


def dump(obj, *hide: str) -> dict:
    return {c.key: getattr(obj, c.key) for c in inspect(obj).mapper.column_attrs
            if c.key != "clinic_id" and c.key not in hide}


def patient_age(p: Patient, on: date | None = None) -> float | None:
    """Age in years. A recorded age is carried forward from the date it was recorded."""
    on = on or date.today()
    if p.birth_date:
        return on.year - p.birth_date.year - ((on.month, on.day) < (p.birth_date.month, p.birth_date.day))
    if p.age_years is None:
        return None
    return p.age_years + (on - (p.age_recorded_on or on)).days // 365


def patient_out(p: Patient) -> dict:
    return dump(p, "phone_hash", "abha_hash") | {"age": patient_age(p), "age_estimated": p.birth_date is None}


def rows(db: Session, model, *where, order=None) -> list:
    return list(db.scalars(select(model).where(*where).order_by(order if order is not None else model.created_at)))


def names(db: Session, ids) -> dict[str, str]:
    ids = {i for i in ids if i}
    return dict(db.execute(select(User.id, User.name).where(User.id.in_(ids))).all()) if ids else {}


def current_vitals(db: Session, encounter_id: str) -> dict[str, Observation]:
    """The measurements the doctor saved. Values that were only heard are in `heard_waiting`."""
    found = rows(db, Observation, Observation.encounter_id == encounter_id, Observation.replaced_at.is_(None))
    if any(o.verification == "heard" for o in found) and not db.get(Encounter, encounter_id).finalized_at:
        found = [o for o in found if o.verification != "heard"]
    return {o.type: o for o in found}


def open_encounter(db: Session, encounter_id: str, *statuses: str) -> Encounter:
    """Load an encounter that may still be changed."""
    enc = get_or_404(db, Encounter, encounter_id, "Consultation")
    allowed = statuses or ("draft",)
    if enc.status not in allowed:
        raise HTTPException(409, {
            "finalized": "This consultation is finalized. Start an amendment to change it.",
            "under_review": "This consultation is in review. Return it to draft to change it.",
            "draft": "Send this consultation to review first."}[enc.status])
    return enc


def touch(db: Session, enc: Encounter, cur: Current, expected: int | None = None) -> None:
    """Raise the revision, refusing if someone else saved first."""
    base = enc.revision if expected is None else expected
    done = db.execute(update(Encounter).where(Encounter.id == enc.id, Encounter.revision == base)
                      .values(revision=base + 1, updated_at=utcnow(), updated_by=cur.user.id)
                      .execution_options(synchronize_session=False)).rowcount
    if not done:
        raise HTTPException(409, "This consultation was changed in another window. Reload to see the latest version.")
    db.refresh(enc)


def clinic_limits(db: Session) -> dict[str, float]:
    """The limits in force for this clinic: the defaults, with any the clinic has changed."""
    own = {x.key: x.value for x in rows(db, SafetyLimit, SafetyLimit.replaced_at.is_(None))}
    return {k: own.get(k, v) for k, v in safety.DEFAULTS.items()}


def case_facts(db: Session, enc: Encounter, extra_vitals: dict | None = None) -> safety.Facts:
    patient = get_or_404(db, Patient, enc.patient_id)
    answers = rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id, HistoryQuestion.answer_status == "answered")
    return safety.Facts(
        age=patient_age(patient), sex=patient.sex,
        vitals={k: o.value for k, o in current_vitals(db, enc.id).items()} | (extra_vitals or {}), limits=clinic_limits(db),
        # "Yes" to "Any chest pain?" carries its meaning in the question, so include both.
        text="\n".join([enc.complaint, enc.history, enc.examination, *(
            f"{a.text}\n{a.answer}" if a.answer.strip().lower().startswith("yes") else a.answer for a in answers)]))


def run_safety(db: Session, enc: Encounter, cur: Current) -> None:
    """Re-evaluate every rule and reconcile with the alerts already recorded."""
    db.flush()
    facts = case_facts(db, enc)
    hits = {(r.id, r.version, finding): r for r, finding in safety.evaluate(facts)}
    existing = rows(db, SafetyAlert, SafetyAlert.encounter_id == enc.id, SafetyAlert.status != "no_longer_triggered")
    for alert in existing:
        if hits.pop((alert.rule_id, alert.rule_version, alert.trigger), None) is None:
            alert.status = "no_longer_triggered"
            record(db, "safety.cleared", user=cur.user, entity="safety_alert", entity_id=alert.id,
                   detail={"rule": alert.rule_id})
    for (rule_id, version, finding), rule in hits.items():
        alert = SafetyAlert(encounter_id=enc.id, patient_id=enc.patient_id, rule_id=rule_id, rule_version=version,
                            rule_status=safety.RULE_STATUS, severity=rule.severity, title=rule.title, trigger=finding,
                            action=rule.action)
        db.add(alert)
        db.flush()
        record(db, "safety.alert", user=cur.user, entity="safety_alert", entity_id=alert.id,
               detail={"rule": rule_id, "version": version, "severity": rule.severity})


def heard_waiting(db: Session, enc: Encounter) -> dict[str, Observation]:
    """Measurements heard in the conversation that the doctor has not saved or dismissed. They are not part of the record."""
    if enc.finalized_at:
        return {}
    # "heard" was used by version 1.2.0, which saved such values without asking. In an open consultation they wait like the rest.
    return {o.type: o for o in rows(db, Observation, Observation.encounter_id == enc.id,
                                    (Observation.verification == "waiting") | ((Observation.verification == "heard") & Observation.replaced_at.is_(None)))}


def heard_medicines_waiting(enc: Encounter) -> list[dict]:
    """Medicines the doctor said and has not saved or dismissed. They are not part of the prescription."""
    return [] if enc.finalized_at else [i for i in (enc.heard_medicines or {}).get("items", []) if i["state"] == "waiting"]


def offer_heard(db: Session, enc: Encounter, cur: Current, readings: dict) -> None:
    """Fills in spoken measurements for the doctor to save. Nothing in the record changes until the doctor does."""
    now, saved, waiting, offered = utcnow(), current_vitals(db, enc.id), heard_waiting(db, enc), []
    for kind, r in readings.items():
        old = waiting.get(kind)
        if old and old.value == r.value:
            continue
        if old:  # said again with another value: the latest one counts
            old.verification, old.replaced_at = "not_used", now
        if kind in saved and saved[kind].value == r.value:
            continue
        # `replaced_at` keeps the value out of the current measurements until it is saved.
        db.add(Observation(encounter_id=enc.id, patient_id=enc.patient_id, type=kind, value=r.value, unit=VITALS[kind][0], measured_at=now,
                           source=HEARD, verification="waiting", heard=r.quote, entered_by=cur.user.id, replaced_at=now))
        offered.append(kind)
    if offered:
        record(db, "vitals.heard", user=cur.user, entity="encounter", entity_id=enc.id, detail={"fields": offered})


def heard_alerts(db: Session, enc: Encounter, waiting: dict[str, Observation]) -> list[dict]:
    """What the safety rules would add if the waiting values were saved, so that a dangerous one is noticed at once."""
    if not waiting:
        return []
    now, then = (safety.evaluate(case_facts(db, enc, extra)) for extra in ({}, {k: o.value for k, o in waiting.items()}))
    known = {(r.id, finding) for r, finding in now}
    return [{"severity": r.severity, "title": r.title, "trigger": finding, "action": r.action}
            for r, finding in then if r.severity != "info" and (r.id, finding) not in known]


def interview_topics(db: Session, enc: Encounter) -> list[interview.Topic]:
    patient = get_or_404(db, Patient, enc.patient_id)
    return interview.topics_for(patient_age(patient), patient.sex)


def interview_out(enc: Encounter) -> dict | None:
    if not (s := enc.interview):
        return None
    return {"state": s["state"], "at": s["at"], "by": s["by"], "prepared": s.get("prepared", False), "topics": [
        {"key": k, "label": interview.BY_KEY[k].label, **s["topics"].get(k, {"state": "missing", "quote": ""})} for k in s["scope"]]}


def stop_interview(enc: Encounter) -> None:
    if enc.interview and enc.interview["state"] == "asking":
        enc.interview = enc.interview | {"state": "stopped"}


def critical_alerts(db: Session, enc: Encounter) -> list[str]:
    return [a.id for a in rows(db, SafetyAlert, SafetyAlert.encounter_id == enc.id, SafetyAlert.status == "active", SafetyAlert.severity == "critical")]


def stop_for_alert(db: Session, enc: Encounter) -> bool:
    """A new critical alert ends the questions: the doctor has to see it now, not after the last question."""
    if not enc.interview or enc.interview["state"] != "asking" or not set(critical_alerts(db, enc)) - set(enc.interview["alerts"]):
        return False
    enc.interview = enc.interview | {"state": "alert"}
    return True


def medication_context(db: Session, enc: Encounter):
    orders = rows(db, MedicationOrder, MedicationOrder.encounter_id == enc.id)
    current = rows(db, Medication, Medication.patient_id == enc.patient_id, Medication.status.in_(["current", "unverified"]))
    allergies = rows(db, Allergy, Allergy.patient_id == enc.patient_id, Allergy.status == "active")
    patient = get_or_404(db, Patient, enc.patient_id)
    basis = [[(o.drug, o.strength, o.dose, o.route, o.frequency, o.duration) for o in orders],
             sorted((m.drug, m.status) for m in current), sorted(a.substance for a in allergies), patient.allergy_status]
    return orders, current, allergies, patient, sha256(json.dumps(basis))


def mismatches(db: Session, enc: Encounter, vitals: dict | None = None) -> dict:
    """Fixed checks, then the AI's latest check with the doctor's responses. `basis` changes when either should be looked at again."""
    patient = get_or_404(db, Patient, enc.patient_id)
    vitals = vitals if vitals is not None else current_vitals(db, enc.id)
    orders, current, allergies, _, plan_hash = medication_context(db, enc)
    conditions = rows(db, Condition, Condition.patient_id == patient.id, Condition.status == "active")
    answers = rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id, HistoryQuestion.answer_status == "answered")
    results = {}
    for r in rows(db, LabResult, LabResult.patient_id == patient.id, LabResult.status == "confirmed"):
        old = results.get(r.analyte_key)
        if not old or (r.report_date or date.min) >= (old.report_date or date.min):
            results[r.analyte_key] = r
    values = {k: o.value for k, o in vitals.items()}
    fixed = consistency.check(consistency.Case(
        age=patient_age(patient), sex=patient.sex, diagnosis=enc.assessment,
        findings="\n".join([enc.complaint, enc.history, enc.examination, *(
            f"{a.text}\n{a.answer}" if a.answer.strip().lower().startswith("yes") else a.answer for a in answers)]),
        conditions=[c.name for c in conditions], vitals=values, limits=clinic_limits(db),
        labs={k: (r.flag, f"{r.analyte} {r.value_text} {r.unit}".strip() + (f", {r.report_date}" if r.report_date else "")) for k, r in results.items()},
        medicines=[(o.drug, True) for o in orders] + [(m.drug, False) for m in current]))
    read = [(d.id, d.analysis["at"]) for d in rows(db, Document, Document.encounter_id == enc.id, Document.analysis_status == "done")]
    basis = sha256(json.dumps([plan_hash, enc.assessment, enc.complaint, enc.history, enc.examination, enc.plan, values, sorted(c.name for c in conditions),
                               sorted((k, r.value_text) for k, r in results.items()), read], default=str))
    checks = rows(db, AIInteraction, AIInteraction.encounter_id == enc.id, AIInteraction.task == "check")
    good = next((i for i in reversed(checks) if i.status == "ok"), None)
    items = rows(db, Suggestion, Suggestion.interaction_id == good.id, order=Suggestion.position) if good else []
    return {
        "fixed": fixed, "status": consistency.STATUS, "basis": basis,
        "worth_checking": bool(enc.assessment.strip() or orders),
        "ai": {"at": good.created_at, "provider": good.provider, "outdated": good.output.get("basis") != basis,
               "items": [{"id": s.id, "action": s.action, "note": s.note, **s.content} for s in items]} if good else None,
        "ai_error": checks[-1].error if checks and checks[-1].status == "failed" else "",
    }


def missing_information(enc: Encounter, vitals: dict) -> list[str]:
    gaps = []
    if not enc.complaint.strip():
        gaps.append("Chief complaint")
    if enc.duration_value is None:
        gaps.append("Duration")
    if not enc.history.strip():
        gaps.append("History")
    labels = {"systolic": "Blood pressure", "pulse": "Pulse", "temperature": "Temperature",
              "resp_rate": "Respiratory rate", "spo2": "SpO₂"}
    gaps += [label for key, label in labels.items() if key not in vitals]
    if not enc.examination.strip():
        gaps.append("Examination")
    return gaps


def latest_notes(db: Session, encounter_id: str) -> dict[str, ClinicalNote]:
    notes = rows(db, ClinicalNote, ClinicalNote.encounter_id == encounter_id, ClinicalNote.status != "replaced",
                 order=ClinicalNote.version)
    return {n.kind: n for n in notes}


def blockers(db: Session, enc: Encounter) -> list[str]:
    """Everything the doctor must complete before finalizing."""
    todo = []
    if rows(db, Recording, Recording.encounter_id == enc.id, Recording.status == "recording"):
        todo.append("Stop the recording.")
    if n := len(heard_waiting(db, enc)):
        todo.append(f"Save or dismiss the {f'{n} values' if n > 1 else 'value'} heard in the conversation.")
    if n := len(heard_medicines_waiting(enc)):
        todo.append(f"Add or dismiss the {f'{n} medicines' if n > 1 else 'medicine'} heard in the conversation.")
    if not enc.complaint.strip():
        todo.append("Enter the chief complaint.")
    if not enc.assessment.strip():
        todo.append("Record your working diagnosis.")
    if not enc.plan.strip():
        todo.append("Record the management plan.")
    open_critical = rows(db, SafetyAlert, SafetyAlert.encounter_id == enc.id, SafetyAlert.status == "active",
                         SafetyAlert.severity == "critical")
    if open_critical:
        todo.append(f"Respond to {len(open_critical)} critical alert{'s' if len(open_critical) > 1 else ''}.")
    orders, *_, plan_hash = medication_context(db, enc)
    if orders:
        checks = rows(db, MedicationCheck, MedicationCheck.encounter_id == enc.id)
        if not checks or checks[-1].plan_hash != plan_hash:
            todo.append("Run the medication check on the current plan.")
        elif not checks[-1].reviewed_at:
            todo.append("Review the medication check.")
    return todo


def note_blockers(db: Session, enc: Encounter) -> list[str]:
    notes, todo = latest_notes(db, enc.id), []
    for kind, label in (("soap", "SOAP note"), ("instructions", "patient instructions")):
        n = notes.get(kind)
        if not n or n.source_revision != enc.revision:
            todo.append(f"Prepare the {label} again, the record has changed.")
        elif n.status != "approved":
            todo.append(f"Approve the {label}.")
    return todo


def lab_out(r: LabResult) -> dict:
    return dump(r)


def workspace(db: Session, enc: Encounter) -> dict:
    """Everything the consultation screen needs, in one response."""
    db.flush()
    by_enc = lambda model, **kw: rows(db, model, model.encounter_id == enc.id, **kw)  # noqa: E731
    patient = get_or_404(db, Patient, enc.patient_id)
    vitals, waiting = current_vitals(db, enc.id), heard_waiting(db, enc)
    offers = {k: {"id": o.id, "value": o.value, "at": o.measured_at, "quote": o.heard or ""} for k, o in waiting.items()}
    interactions = by_enc(AIInteraction)
    latest = {i.task: i for i in interactions}
    reasoning = latest.get("reasoning")
    good = next((i for i in reversed(interactions) if i.task == "reasoning" and i.status == "ok"), None)
    suggestions = rows(db, Suggestion, Suggestion.interaction_id == good.id, order=Suggestion.position) if good else []
    documents = by_enc(Document)
    labs = rows(db, LabResult, LabResult.document_id.in_([d.id for d in documents])) if documents else []
    orders, meds, allergies, _, plan_hash = medication_context(db, enc)
    checks = by_enc(MedicationCheck)
    check = checks[-1] if checks else None
    alerts = by_enc(SafetyAlert)
    order = {"critical": 0, "important": 1, "info": 2}
    alerts.sort(key=lambda a: (a.status != "active", order[a.severity], a.created_at))
    notes = latest_notes(db, enc.id)
    who = names(db, [enc.doctor_id, enc.updated_by, enc.finalized_by, *(a.acknowledged_by for a in alerts),
                     *(n.approved_by for n in notes.values())])
    return {
        "encounter": dump(enc, "interview", "heard_medicines") | {"doctor_name": who.get(enc.doctor_id, ""), "finalized_by_name": who.get(enc.finalized_by, "")},
        "patient": patient_out(patient),
        "allergies": [dump(a) for a in allergies], "medications": [dump(m) for m in meds],
        "conditions": [dump(c) for c in rows(db, Condition, Condition.patient_id == enc.patient_id, Condition.status == "active")],
        "vitals": {k: {"value": o.value, "unit": VITALS[k][0], "measured_at": o.measured_at, "source": o.source,
                       "verification": o.verification, "quote": o.heard or ""} for k, o in vitals.items()},
        "heard_waiting": offers, "heard_alerts": heard_alerts(db, enc, waiting),
        "heard_instead": offers,  # the name that screens opened before version 1.2.1 look for
        "missing": missing_information(enc, vitals),
        "interview": interview_out(enc), "interview_topics": [{"key": t.key, "label": t.label} for t in interview_topics(db, enc)],
        "alerts": [dump(a) | {"acknowledged_by_name": who.get(a.acknowledged_by, "")} for a in alerts],
        "questions": [dump(q) for q in rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id,
                                            order=HistoryQuestion.position)],
        "ai": {task: {"status": i.status, "error": i.error, "provider": i.provider, "model": i.model,
                      "at": i.created_at} for task, i in latest.items()},
        "reasoning": None if not good else {
            "id": good.id, "provider": good.provider, "model": good.model, "at": good.created_at,
            "knowledge_version": good.knowledge_version, "outdated": good.encounter_revision != enc.revision,
            "last_attempt_failed": reasoning.status == "failed",
            "output": good.output, "suggestions": [dump(s) for s in suggestions]},
        "reminder_options": reminder_options(patient),
        "documents": [dump(d, "storage_key", "checksum") for d in documents], "labs": [lab_out(r) for r in labs],
        "orders": [dump(o) for o in orders], 
        "heard_medicines": [i | {"changes": any(dictation.same_drug(o.drug, i["drug"]) for o in orders)} for i in heard_medicines_waiting(enc)],
        "mismatches": mismatches(db, enc, vitals),
        "medication_check": dump(check, "plan_hash") | {"outdated": check.plan_hash != plan_hash} if check and orders else None,
        "notes": {k: dump(n) | {"outdated": n.source_revision != enc.revision,
                                "approved_by_name": who.get(n.approved_by, "")} for k, n in notes.items()},
        "messages": [dump(m, "recipient") for m in by_enc(Message)],
        "blockers": blockers(db, enc), "note_blockers": note_blockers(db, enc) if enc.status == "under_review" else [],
    }
