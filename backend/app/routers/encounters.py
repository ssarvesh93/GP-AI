from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..ai.gateway import run_task
from ..audit import record
from ..clinical import areas, drugs, notes
from ..clinical.conversation import current_summary
from ..config import feature_on
from .. import speech
from ..db import utcnow
from ..messaging import TEMPLATE, TEMPLATE_VERSION, channel_problem, clinic_today, deliver, reminder_text, test_email
from ..models import (AIInteraction, PrivacyRecord, ClinicalNote, Condition, Document, Encounter, EncounterVersion, HistoryQuestion, LabResult,
                      MedicationCheck, MedicationOrder, Message, Observation, Patient, SafetyAlert, Suggestion)
from ..schemas import (VITALS, ReminderPlan, Acknowledge, CheckReview, EncounterCreate, EncounterPatch, NoteEdit, OrderIn, QuestionIn,
                       QuestionMode, QuestionPatch, Reason, ReminderIn, SuggestionAction, VitalsIn)
from ..security import Current, active_doctor, doctor, get_db, get_or_404
from ..services import (blockers, current_vitals, dump, heard_waiting, latest_notes, medication_context, mismatches, names, note_blockers, open_encounter,
                        patient_age, rows, run_safety, stop_for_alert, stop_interview, touch, workspace)

router = APIRouter(tags=["encounters"])


def _done(db: Session, enc: Encounter) -> dict:
    out = workspace(db, enc)
    db.commit()
    return out


@router.get("/dashboard")
def dashboard(cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    today = clinic_today(cur.clinic)
    tz = ZoneInfo(cur.clinic.timezone)
    start = datetime.combine(today, time.min, tz)
    todays = rows(db, Encounter, Encounter.created_at >= start, Encounter.created_at < start + timedelta(days=1))
    unfinished = rows(db, Encounter, Encounter.status != "finalized", Encounter.created_at < start, order=Encounter.created_at.desc())
    follow = rows(db, Encounter, Encounter.status == "finalized", Encounter.follow_up_date >= today - timedelta(days=7),
                  Encounter.follow_up_date <= today + timedelta(days=7), order=Encounter.follow_up_date)
    pending = db.execute(select(Document.id, Document.filename, Document.patient_id, Document.encounter_id, Document.created_at)
                         .where(Document.id.in_(select(LabResult.document_id).where(LabResult.status == "proposed")))
                         .order_by(Document.created_at.desc()).limit(20)).all()
    alerts = rows(db, SafetyAlert, SafetyAlert.status == "active", SafetyAlert.severity == "critical", order=SafetyAlert.created_at.desc())
    ids = {e.patient_id for e in [*todays, *unfinished, *follow]} | {d.patient_id for d in pending} | {a.patient_id for a in alerts}
    people = {p.id: p for p in rows(db, Patient, Patient.id.in_(ids))} if ids else {}
    came_back = {e.patient_id: e.created_at for e in sorted(todays, key=lambda e: e.created_at)}

    def who(pid):
        p = people[pid]
        return {"patient_id": p.id, "patient_name": p.name, "local_id": p.local_id, "age": patient_age(p), "sex": p.sex}

    def visit(e):
        return who(e.patient_id) | {"id": e.id, "complaint": e.complaint, "status": e.status, "created_at": e.created_at}

    return {
        "today": [visit(e) for e in todays], "unfinished": [visit(e) for e in unfinished[:20]],
        "follow_ups": [who(e.patient_id) | {"id": e.id, "date": e.follow_up_date, "complaint": e.complaint,
                                            "overdue": e.follow_up_date < today and e.patient_id not in came_back} for e in follow],
        "reports": [who(d.patient_id) | {"id": d.id, "filename": d.filename, "encounter_id": d.encounter_id} for d in pending],
        "alerts": [who(a.patient_id) | {"id": a.id, "encounter_id": a.encounter_id, "title": a.title, "trigger": a.trigger} for a in alerts[:20]],
    }


@router.get("/dashboard/areas")
def area_monitor(cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """The small monitor of illnesses and symptoms seen at this clinic. It reads only the cases without identity."""
    return areas.monitor(db, cur.clinic, clinic_today(cur.clinic)) if feature_on("area_monitor") else None


@router.post("/encounters", status_code=201)
def start(body: EncounterCreate, cur: Current = Depends(active_doctor), db: Session = Depends(get_db)):
    p = get_or_404(db, Patient, body.patient_id, "Patient")
    enc = Encounter(patient_id=p.id, doctor_id=cur.user.id, updated_by=cur.user.id)
    db.add(enc)
    db.flush()
    record(db, "encounter.create", user=cur.user, entity="encounter", entity_id=enc.id)
    db.commit()
    return {"id": enc.id}


@router.get("/encounters/{encounter_id}")
def read(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = get_or_404(db, Encounter, encounter_id, "Consultation")
    record(db, "encounter.view", user=cur.user, entity="encounter", entity_id=enc.id)
    return _done(db, enc)


@router.patch("/encounters/{encounter_id}")
def save(encounter_id: str, body: EncounterPatch, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    fields = {k: getattr(body, k) for k in body.model_fields_set - {"revision"}}
    text_fields = {"duration_value", "follow_up_date"}
    fields = {k: ("" if v is None and k not in text_fields else v) for k, v in fields.items()}
    if fields.get("duration_unit") == "":
        fields.pop("duration_unit")
    if (day := fields.get("follow_up_date")) and day != enc.follow_up_date and day < clinic_today(cur.clinic):
        raise HTTPException(422, "The follow-up date is in the past.")
    changed = [k for k, v in fields.items() if getattr(enc, k) != v]
    if changed:
        touch(db, enc, cur, body.revision)
        for k in changed:
            setattr(enc, k, fields[k])
        if {"complaint", "history", "examination"} & set(changed):
            run_safety(db, enc, cur)
        record(db, "encounter.update", user=cur.user, entity="encounter", entity_id=enc.id, detail={"fields": sorted(changed)})
    return _done(db, enc)


@router.put("/encounters/{encounter_id}/vitals")
def save_vitals(encounter_id: str, body: VitalsIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    now = utcnow()
    at = body.measured_at or now
    if at > now + timedelta(minutes=5):
        raise HTTPException(422, "The measurement time is in the future.")
    existing, changed, dismissed, from_talk = current_vitals(db, enc.id), [], [], []
    waiting = {k: o for k, o in heard_waiting(db, enc).items() if body.heard is None or o.id in body.heard}
    for kind, value in body.values.items():
        old, said = existing.get(kind), waiting.get(kind)
        use = said is not None and said.value == value and not (old and old.value == value)
        if said and not use:
            said.verification, said.replaced_at = "not_used", now
            dismissed.append(kind)
        if old and value is not None and old.value == value and (body.measured_at is None or old.measured_at == at):
            continue
        if not old and value is None:
            continue
        if old:
            old.replaced_at = now
        if use:
            said.verification, said.replaced_at, said.entered_by = "confirmed", None, cur.user.id
            from_talk.append(kind)
        elif value is not None:
            db.add(Observation(encounter_id=enc.id, patient_id=enc.patient_id, type=kind, value=value, unit=VITALS[kind][0],
                               measured_at=at, entered_by=cur.user.id))
        changed.append(kind)
    if changed:
        touch(db, enc, cur)
        record(db, "vitals.update", user=cur.user, entity="encounter", entity_id=enc.id,
               detail={"fields": changed} | ({"from_conversation": from_talk} if from_talk else {}))
    if dismissed:
        record(db, "vitals.heard_dismissed", user=cur.user, entity="encounter", entity_id=enc.id, detail={"fields": dismissed})
    if changed or dismissed:
        run_safety(db, enc, cur)
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/alerts/{alert_id}/acknowledge")
def acknowledge(encounter_id: str, alert_id: str, body: Acknowledge, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    alert = get_or_404(db, SafetyAlert, alert_id, "Alert")
    if alert.encounter_id != encounter_id or alert.status != "active":
        raise HTTPException(409, "This alert is no longer active.")
    alert.status, alert.disposition = "acknowledged", body.disposition
    alert.acknowledged_by, alert.acknowledged_at = cur.user.id, utcnow()
    record(db, "safety.acknowledge", user=cur.user, entity="safety_alert", entity_id=alert.id,
           detail={"rule": alert.rule_id, "version": alert.rule_version})
    return _done(db, get_or_404(db, Encounter, encounter_id))


# --- History questions ---------------------------------------------------------------

def _next_position(db, enc):
    return max((q.position for q in rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id)), default=0) + 1


@router.post("/encounters/{encounter_id}/questions/suggest")
def suggest_questions(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    if not enc.complaint.strip():
        raise HTTPException(422, "Enter the chief complaint first.")
    result = run_task(db, enc, cur, "history")
    if result.status == "ok":
        seen = {q.original_text.lower() for q in rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id)}
        pos = _next_position(db, enc)
        for i, q in enumerate(q for q in result.output["questions"] if q["text"].lower() not in seen):
            db.add(HistoryQuestion(encounter_id=enc.id, interaction_id=result.id, text=q["text"], original_text=q["text"],
                                   reason=q["reason"], position=pos + i))
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/questions")
def add_question(encounter_id: str, body: QuestionIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    db.add(HistoryQuestion(encounter_id=enc.id, text=body.text, original_text=body.text, origin="doctor", status="authorized",
                           position=_next_position(db, enc)))
    record(db, "question.add", user=cur.user, entity="encounter", entity_id=enc.id)
    return _done(db, enc)


def _in_english(said: str, typed_in: str) -> tuple[str, str | None]:
    """The record is kept in English. What was typed is kept beside it. If the translation fails, the answer is saved as it was typed."""
    if not speech.not_english(said) and typed_in == "en-IN":
        return said, None
    try:
        english = speech.to_english(said)[:4000]
    except speech.SpeechError:
        return said, None
    return (english, said) if english.lower() != said.lower() else (said, None)


@router.patch("/encounters/{encounter_id}/questions/{question_id}")
def update_question(encounter_id: str, question_id: str, body: QuestionPatch, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    q = get_or_404(db, HistoryQuestion, question_id, "Question")
    if q.encounter_id != enc.id:
        raise HTTPException(404, "Question not found.")
    new = body.model_dump(exclude_unset=True, exclude_none=True)
    typed_in = new.pop("typed_in", "en-IN")
    answering = "answer_status" in new or "answer" in new
    if answering:
        if new.get("status", q.status) != "authorized":
            raise HTTPException(409, "Authorize this question before recording an answer.")
        by = new.get("answered_by", "doctor")
        if by == "patient" and not enc.question_mode:
            raise HTTPException(409, "Patient question mode has been stopped.")
        if new.get("answer_status", q.answer_status) == "answered" and not new.get("answer", q.answer).strip():
            raise HTTPException(422, "Enter the answer.")
        # A patient's own answer always waits for the doctor. The doctor's entry is their confirmation.
        q.answered_by, q.verified = by, by == "doctor"
        q.answer_original = None
        if said := new.get("answer", "").strip():
            new["answer"], q.answer_original = _in_english(said, typed_in)
    elif new.get("verified") and q.answer_status == "unanswered":
        raise HTTPException(409, "There is no answer to review yet.")
    for k, v in new.items():
        if k == "answered_by" or (k == "verified" and answering):
            continue
        setattr(q, k, v)
    if q.answer_status == "unanswered":
        q.answer, q.verified, q.answered_by = "", False, ""
    if q.status == "rejected":
        q.answer_status, q.answer, q.verified = "unanswered", "", False
    touch(db, enc, cur)
    run_safety(db, enc, cur)
    stop_for_alert(db, enc)
    record(db, "question.update", user=cur.user, entity="question", entity_id=q.id,
           detail={"fields": sorted(new), "status": q.status, "answer_status": q.answer_status})
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/question-mode")
def question_mode(encounter_id: str, body: QuestionMode, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    enc.question_mode = body.on
    if not body.on:
        stop_interview(enc)
    record(db, "question_mode." + ("start" if body.on else "stop"), user=cur.user, entity="encounter", entity_id=enc.id)
    return _done(db, enc)


# --- Clinical reasoning --------------------------------------------------------------

@router.post("/encounters/{encounter_id}/reasoning")
def reasoning(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    if not enc.complaint.strip():
        raise HTTPException(422, "Enter the chief complaint first.")
    result = run_task(db, enc, cur, "reasoning")
    if result.status == "ok":
        groups = (("differential", "differentials"), ("red_flag", "red_flags"), ("investigation", "investigations"), ("management", "management"))
        items = [(kind, item) for kind, key in groups for item in result.output[key]]
        for i, (kind, item) in enumerate(items):
            db.add(Suggestion(interaction_id=result.id, encounter_id=enc.id, kind=kind, position=i, content=item))
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/suggestions/{suggestion_id}")
def decide(encounter_id: str, suggestion_id: str, body: SuggestionAction, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Record the doctor's decision. Accepting never writes to the record or places an order."""
    enc = open_encounter(db, encounter_id)
    s = get_or_404(db, Suggestion, suggestion_id, "Suggestion")
    if s.encounter_id != enc.id:
        raise HTTPException(404, "Suggestion not found.")
    s.action, s.note = body.action, body.note
    s.modified_text = body.modified_text if body.action == "modified" else ""
    s.acted_by, s.acted_at = (None, None) if body.action == "pending" else (cur.user.id, utcnow())
    ai = get_or_404(db, AIInteraction, s.interaction_id)
    record(db, f"suggestion.{body.action}", user=cur.user, entity="suggestion", entity_id=s.id,
           detail={"kind": s.kind, "provider": ai.provider, "model": ai.model, "prompt": ai.prompt_version, "knowledge": ai.knowledge_version})
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/mismatches")
def check_together(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """The AI looks for medicines, diagnosis, findings and reports that do not fit together."""
    if not feature_on("mismatch_check"):
        raise HTTPException(409, "The AI mismatch check is switched off for now. The fixed checks still run.")
    enc = open_encounter(db, encounter_id)
    before = mismatches(db, enc)
    if not before["worth_checking"]:
        raise HTTPException(422, "Enter a diagnosis or a medicine first.")
    result = run_task(db, enc, cur, "check", extra={"already_shown": [f["title"] for f in before["fixed"]]})
    if result.status == "ok":
        # What the doctor has already answered is not asked again while the same mismatch stands.
        answered = {s.content.get("title", "").lower(): s for s in rows(db, Suggestion, Suggestion.encounter_id == enc.id, Suggestion.kind == "mismatch")
                    if s.action != "pending"}
        result.output = result.output | {"basis": before["basis"]}
        for i, item in enumerate(result.output["mismatches"]):
            old = answered.get(item["title"].lower())
            db.add(Suggestion(interaction_id=result.id, encounter_id=enc.id, kind="mismatch", position=i, content=item, action=old.action if old else "pending",
                              note=old.note if old else "", acted_by=old.acted_by if old else None, acted_at=old.acted_at if old else None))
    return _done(db, enc)


# --- Medicines -----------------------------------------------------------------------

@router.get("/drugs")
def drug_catalog(cur: Current = Depends(doctor)):
    src = drugs.get_source()
    return {"source": src.name, "version": src.version, "names": src.catalog()}


@router.post("/encounters/{encounter_id}/orders")
def add_order(encounter_id: str, body: OrderIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    o = MedicationOrder(encounter_id=enc.id, prescribed_by=cur.user.id, **body.model_dump())
    db.add(o)
    touch(db, enc, cur)
    db.flush()
    record(db, "prescription.create", user=cur.user, entity="medication_order", entity_id=o.id)
    return _done(db, enc)


def _order(db, enc, order_id):
    o = get_or_404(db, MedicationOrder, order_id, "Medicine")
    if o.encounter_id != enc.id:
        raise HTTPException(404, "Medicine not found.")
    return o


@router.put("/encounters/{encounter_id}/orders/{order_id}")
def change_order(encounter_id: str, order_id: str, body: OrderIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    o = _order(db, enc, order_id)
    changed = [k for k, v in body.model_dump().items() if getattr(o, k) != v]
    for k in changed:
        setattr(o, k, getattr(body, k))
    touch(db, enc, cur)
    record(db, "prescription.update", user=cur.user, entity="medication_order", entity_id=o.id, detail={"fields": changed})
    return _done(db, enc)


@router.delete("/encounters/{encounter_id}/orders/{order_id}")
def remove_order(encounter_id: str, order_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    o = _order(db, enc, order_id)
    db.delete(o)
    touch(db, enc, cur)
    record(db, "prescription.remove", user=cur.user, entity="medication_order", entity_id=order_id)
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/medication-check")
def check_medicines(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    orders, current_meds, allergies, patient, plan_hash = medication_context(db, enc)
    if not orders:
        raise HTTPException(422, "Add a medicine first.")
    src = drugs.get_source()
    check = MedicationCheck(encounter_id=enc.id, plan_hash=plan_hash, source=src.name, source_version=src.version,
                            findings=drugs.check_plan(orders, current_meds, allergies, patient.allergy_status))
    db.add(check)
    db.flush()
    record(db, "medication.check", user=cur.user, entity="medication_check", entity_id=check.id,
           detail={"source_version": src.version, "warnings": sum(f["status"] == "warning" for f in check.findings)})
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/medication-check/{check_id}/review")
def review_check(encounter_id: str, check_id: str, body: CheckReview, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    check = get_or_404(db, MedicationCheck, check_id, "Medication check")
    if check.encounter_id != enc.id or check.plan_hash != medication_context(db, enc)[-1]:
        raise HTTPException(409, "The plan has changed. Run the check again.")
    if any(f["status"] == "warning" and f["severity"] == "critical" for f in check.findings) and len(body.decision_note) < 3:
        raise HTTPException(422, "Explain your decision, because this check has a critical warning.")
    check.reviewed_by, check.reviewed_at, check.decision_note = cur.user.id, utcnow(), body.decision_note
    record(db, "medication.review", user=cur.user, entity="medication_check", entity_id=check.id)
    return _done(db, enc)


# --- Review, approval and finalization -------------------------------------------------

def _draft_notes(db: Session, enc: Encounter, cur: Current) -> None:
    orders, meds, allergies, patient, _ = medication_context(db, enc)
    docs = select(Document.id).where(Document.encounter_id == enc.id)
    contents = {
        "soap": notes.soap(
            patient, patient_age(patient), enc, current_vitals(db, enc.id),
            rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id, order=HistoryQuestion.position),
            rows(db, Condition, Condition.patient_id == patient.id, Condition.status == "active"), allergies, meds,
            rows(db, LabResult, LabResult.document_id.in_(docs), LabResult.status == "confirmed"), orders,
            rows(db, Suggestion, Suggestion.encounter_id == enc.id),
            rows(db, Document, Document.encounter_id == enc.id, Document.analysis_reviewed_at.is_not(None))),
        "instructions": notes.instructions(enc, orders),
    }
    existing = latest_notes(db, enc.id)
    for kind, content in contents.items():
        old = existing.get(kind)
        if old and old.source_revision == enc.revision:
            continue  # nothing changed, so keep the doctor's edits and approval
        if old:
            if kind == "instructions" and old.content.get("when_to_seek_help"):
                content["when_to_seek_help"] = old.content["when_to_seek_help"]  # written by the doctor, not derived
            old.status = "replaced"
        db.add(ClinicalNote(encounter_id=enc.id, kind=kind, version=old.version + 1 if old else 1, content=content,
                            source_revision=enc.revision, author_id=cur.user.id))


@router.post("/encounters/{encounter_id}/review")
def send_to_review(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    if todo := blockers(db, enc):
        raise HTTPException(409, "Before review: " + " ".join(todo))
    _draft_notes(db, enc, cur)
    enc.status, enc.question_mode = "under_review", False
    stop_interview(enc)
    record(db, "encounter.review", user=cur.user, entity="encounter", entity_id=enc.id)
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/reopen")
def back_to_draft(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id, "under_review")
    enc.status = "draft"
    record(db, "encounter.back_to_draft", user=cur.user, entity="encounter", entity_id=enc.id)
    return _done(db, enc)


def _note(db, enc, kind) -> ClinicalNote:
    n = latest_notes(db, enc.id).get(kind)
    if not n:
        raise HTTPException(404, "Note not found.")
    return n


@router.put("/encounters/{encounter_id}/notes/{kind}")
def edit_note(encounter_id: str, kind: str, body: NoteEdit, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id, "under_review")
    n = _note(db, enc, kind)
    if set(body.content) != set(n.content):
        raise HTTPException(422, "The note sections do not match.")
    if body.content != n.content:
        n.content, n.edited, n.author_id = body.content, True, cur.user.id
        n.status, n.approved_by, n.approved_at = "draft", None, None  # an edit always needs approving again
        record(db, "note.edit", user=cur.user, entity="clinical_note", entity_id=n.id, detail={"kind": kind})
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/notes/{kind}/approve")
def approve_note(encounter_id: str, kind: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id, "under_review")
    n = _note(db, enc, kind)
    if n.source_revision != enc.revision:
        raise HTTPException(409, "The record changed after this note was prepared.")
    n.status, n.approved_by, n.approved_at = "approved", cur.user.id, utcnow()
    record(db, "note.approve", user=cur.user, entity="clinical_note", entity_id=n.id, detail={"kind": kind, "version": n.version})
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/finalize")
def finalize(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id, "under_review")
    if enc.doctor_id != cur.user.id:
        raise HTTPException(403, "Only the doctor responsible for this consultation can finalize it.")
    if todo := blockers(db, enc) + note_blockers(db, enc):
        raise HTTPException(409, "Before finalizing: " + " ".join(todo))
    # Claim the transition, so a double click cannot finalize twice.
    if not db.execute(update(Encounter).where(Encounter.id == enc.id, Encounter.status == "under_review")
                      .values(status="finalized", finalized_at=utcnow(), finalized_by=cur.user.id)
                      .execution_options(synchronize_session=False)).rowcount:
        raise HTTPException(409, "This consultation is already finalized.")
    db.refresh(enc)
    number = len(rows(db, EncounterVersion, EncounterVersion.encounter_id == enc.id)) + 1
    snap = workspace(db, enc)
    keep = ("encounter", "vitals", "alerts", "questions", "orders", "medication_check", "notes", "labs", "allergies", "medications", "conditions", "documents")
    talk = current_summary(db, enc.id)
    db.add(EncounterVersion(encounter_id=enc.id, number=number, snapshot={k: snap[k] for k in keep} | {"conversation_summary": dump(talk) if talk else None}, reason=enc.amendment_reason,
                            author_id=cur.user.id))
    areas.store_case(db, enc, cur.clinic)
    record(db, "encounter.finalize", user=cur.user, entity="encounter", entity_id=enc.id, detail={"version": number})
    if enc.reminder_channel:
        text = reminder_text(cur.clinic, enc.follow_up_date) if enc.follow_up_date else ""
        again = rows(db, Message, Message.encounter_id == enc.id, Message.channel == enc.reminder_channel, Message.status.in_(("scheduled", "sent", "simulated")))
        try:
            if not any(m.body == text for m in again):
                _schedule(db, cur, enc, enc.reminder_channel)  # sent by the reminder service, so a slow mail server holds nobody up
        except HTTPException:
            pass  # finalizing never fails for a reminder. The screen sees that none was made, and says so.
    return _done(db, enc)


@router.post("/encounters/{encounter_id}/amend")
def amend(encounter_id: str, body: Reason, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """The only way to change a finalized record. The finalized version is kept in full."""
    enc = open_encounter(db, encounter_id, "finalized")
    if enc.doctor_id != cur.user.id:
        raise HTTPException(403, "Only the doctor responsible for this consultation can amend it.")
    enc.status, enc.amendment_reason, enc.finalized_at, enc.finalized_by = "draft", body.reason, None, None
    for m in rows(db, Message, Message.encounter_id == enc.id, Message.status == "scheduled"):
        m.status, m.error = "cancelled", "Consultation reopened for amendment."
    areas.remove_case(db, enc)  # stored again, corrected, when the amendment is finalized
    record(db, "encounter.amend", user=cur.user, entity="encounter", entity_id=enc.id)
    return _done(db, enc)


@router.get("/encounters/{encounter_id}/versions")
def versions(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = get_or_404(db, Encounter, encounter_id, "Consultation")
    found = rows(db, EncounterVersion, EncounterVersion.encounter_id == enc.id, order=EncounterVersion.number)
    who = names(db, [v.author_id for v in found])
    record(db, "encounter.versions", user=cur.user, entity="encounter", entity_id=enc.id)
    db.commit()
    return [dump(v) | {"author_name": who.get(v.author_id, "")} for v in found]


# --- Follow-up reminders ---------------------------------------------------------------

@router.post("/encounters/{encounter_id}/reminders")
def schedule_reminder(encounter_id: str, body: ReminderIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = get_or_404(db, Encounter, encounter_id, "Consultation")
    m = _schedule(db, cur, enc, body.channel, body.send_at)
    db.commit()
    if m.send_at <= utcnow():
        deliver(db, m)
    return _done(db, enc)


@router.put("/encounters/{encounter_id}/reminder-plan")
def plan_reminder(encounter_id: str, body: ReminderPlan, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Keeps the doctor's wish for a reminder until the consultation is finalized. Uses the contact details saved for this patient."""
    enc = open_encounter(db, encounter_id, "draft", "under_review")
    if body.channel:
        patient = get_or_404(db, Patient, enc.patient_id)
        if not enc.follow_up_date:
            raise HTTPException(422, "Set a follow-up date first.")
        if problem := channel_problem(body.channel) or (test_email() if body.channel == "email" else ""):
            raise HTTPException(409, problem)
        if body.email and body.channel == "email" and not patient.email:
            patient.email = body.email
            record(db, "patient.correct", user=cur.user, entity="patient", entity_id=patient.id, detail={"fields": ["email"]})
        if body.agreed and not (patient.contact_permissions or {}).get(body.channel):
            patient.contact_permissions = (patient.contact_permissions or {}) | {body.channel: True}
            db.add(PrivacyRecord(patient_id=patient.id, kind="communication_permission", detail=body.channel, status="granted",
                                 notice_version=cur.clinic.privacy_notice_version, recorded_by=cur.user.id))
        _recipient(patient, body.channel)
    enc.reminder_channel = body.channel
    record(db, "message.plan", user=cur.user, entity="encounter", entity_id=enc.id, detail={"channel": body.channel or "none"})
    return _done(db, enc)


def _recipient(patient: Patient, channel: str) -> str:
    if not (patient.contact_permissions or {}).get(channel):
        raise HTTPException(409, f"The patient has not agreed to be contacted by {channel}. Update their profile first.")
    to = patient.email if channel == "email" else patient.phone
    if not to:
        raise HTTPException(422, f"No {'email address' if channel == 'email' else 'phone number'} is recorded for this patient.")
    return to


def _schedule(db: Session, cur: Current, enc: Encounter, channel: str, send_at: datetime | None = None) -> Message:
    if enc.status != "finalized":
        raise HTTPException(409, "Finalize the consultation before sending a reminder.")
    if not enc.follow_up_date or enc.follow_up_date < clinic_today(cur.clinic):
        raise HTTPException(422, "This consultation has no upcoming follow-up date.")
    patient = get_or_404(db, Patient, enc.patient_id)
    recipient = _recipient(patient, channel)
    day_before = datetime.combine(enc.follow_up_date - timedelta(days=1), time(10), ZoneInfo(cur.clinic.timezone))
    m = Message(patient_id=patient.id, encounter_id=enc.id, channel=channel, recipient=recipient, template=TEMPLATE,
                template_version=TEMPLATE_VERSION, body=reminder_text(cur.clinic, enc.follow_up_date),
                send_at=max(send_at or day_before, utcnow()), created_by=cur.user.id)
    db.add(m)
    db.flush()
    record(db, "message.schedule", user=cur.user, entity="message", entity_id=m.id, detail={"channel": m.channel})
    return m


@router.post("/encounters/{encounter_id}/reminders/{message_id}/{action}")
def change_reminder(encounter_id: str, message_id: str, action: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    m = get_or_404(db, Message, message_id, "Reminder")
    enc = get_or_404(db, Encounter, encounter_id, "Consultation")
    if m.encounter_id != enc.id:
        raise HTTPException(404, "Reminder not found.")
    if action == "cancel" and m.status == "scheduled":
        m.status, m.error = "cancelled", "Cancelled by the doctor."
    elif action == "retry" and m.status in ("failed", "sending") and enc.status == "finalized":
        m.status, m.send_at = "scheduled", utcnow()
    else:
        raise HTTPException(409, "That is not possible for this reminder now.")
    record(db, f"message.{action}", user=cur.user, entity="message", entity_id=m.id)
    db.commit()
    if action == "retry":
        deliver(db, m)
    return _done(db, enc)
