"""GP-AI asks the patient, one question after another, until the topics the doctor allowed are complete."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..ai.builtin import prepared_questions, statements
from ..ai.deidentify import scrub
from ..ai.gateway import run_task
from ..audit import record
from ..clinical import interview
from ..config import feature_on, get_settings
from ..db import utcnow
from ..models import Allergy, Condition, Encounter, HistoryQuestion, Medication, Patient
from ..schemas import InterviewIn
from ..security import Current, doctor, get_db, get_or_404
from ..services import critical_alerts, interview_topics, open_encounter, rows, stop_for_alert, workspace
from .listening import LIVE_CHARS, _heard

router = APIRouter(tags=["interview"])


def _done(db: Session, enc: Encounter) -> dict:
    out = workspace(db, enc)
    db.commit()
    return out


@router.post("/encounters/{encounter_id}/interview")
def start(encounter_id: str, body: InterviewIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """The doctor allows questions on these topics, once. It opens the small window for the questions."""
    if not feature_on("continuous_questions"):
        raise HTTPException(409, "Asking without a break is switched off for now. You can still choose questions one by one.")
    enc = open_encounter(db, encounter_id)
    allowed = [t.key for t in interview_topics(db, enc) if t.key in body.topics]
    if not allowed:
        raise HTTPException(422, "Choose at least one topic.")
    before = rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id)
    enc.interview = {"state": "asking", "at": utcnow().isoformat(), "by": cur.user.name, "scope": allowed, "topics": {}, "failures": 0,
                     "from": max((q.position for q in before), default=0), "alerts": critical_alerts(db, enc)}
    enc.question_mode = True
    record(db, "interview.allow", user=cur.user, entity="encounter", entity_id=enc.id, detail={"topics": allowed})
    return _done(db, enc)


def _waiting(db: Session, enc: Encounter) -> list:
    return rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id, HistoryQuestion.status == "authorized",
                HistoryQuestion.answer_status == "unanswered")


def _known(db: Session, enc: Encounter) -> dict[str, str]:
    """What the record already holds, without asking an AI."""
    out = {}
    if enc.complaint.strip():
        out["main"] = enc.complaint.strip()
    if enc.duration_value is not None:
        out["duration"] = f"{enc.duration_value} {enc.duration_unit}"
    if known := rows(db, Allergy, Allergy.patient_id == enc.patient_id, Allergy.status == "active"):
        out["allergies"] = ", ".join(a.substance for a in known)
    elif get_or_404(db, Patient, enc.patient_id).allergy_status == "none_known":
        out["allergies"] = "No known allergies"
    return out


@router.post("/encounters/{encounter_id}/interview/next")
def next_question(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Adds the next question, or ends the questions when the allowed topics are complete."""
    enc = open_encounter(db, encounter_id)
    if not enc.question_mode or not enc.interview:
        raise HTTPException(409, "The questions have been stopped.")
    if stop_for_alert(db, enc) or enc.interview["state"] != "asking" or _waiting(db, enc):
        return _done(db, enc)
    s = enc.interview
    asked = [interview.Asked(q.topic or "", q.text, "rejected" if q.status == "rejected" else q.answer_status, q.answer, q.position > s["from"])
             for q in rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id, order=HistoryQuestion.position) if q.status != "proposed"]
    known, scope = _known(db, enc), s["scope"]
    state, question, result, failures = "asking", None, None, s["failures"]
    if sum(a.now for a in asked) >= interview.MOST:
        state, topics = "limit", s["topics"]
    else:
        out, (heard, patient) = None, _heard(db, enc, required=False)
        # After two failures in a row, the patient is not kept waiting for a third.
        if failures < 2 and get_settings().ai_provider != "builtin":
            result = run_task(db, enc, cur, "interview", heard=heard[-LIVE_CHARS:], extra={
                "topics": [{"topic": k, "complete_when": interview.BY_KEY[k].needed, "already_recorded": k in known} for k in scope],
                "do_not_ask": [scrub(a.text, patient) for a in asked if a.status == "rejected"]})
            if result.status == "ok":
                out, failures = result.output, 0
            else:
                result, failures = None, failures + 1
            # The answer took a while. The doctor may have stopped the questions, or another window may have asked already.
            db.flush()
            db.expire_all()
            enc = db.scalar(select(Encounter).where(Encounter.id == enc.id).with_for_update())
            if not enc.question_mode or not enc.interview or enc.interview["at"] != s["at"] or enc.interview["state"] != "asking" or _waiting(db, enc):
                return _done(db, enc)
        if out is None:
            t, q = interview.without_ai(scope, known, asked, prepared_questions("\n".join([enc.complaint, enc.history, statements(heard)])))
            out = {"topics": t, "questions": q}
        said = "\n".join([enc.complaint, enc.history, enc.examination, statements(heard),
                          *(interview.as_said(a) for a in asked if a.status in ("answered", "negative")), *_background(db, enc)])
        topics, question = interview.decide(scope, known, asked, said, out)
        state = "asking" if question else "complete"
        if question and question["prepared"]:
            result = None
    enc.interview = s | {"state": state, "topics": topics, "failures": failures,
                            "prepared": s.get("prepared", False) or (question is not None and result is None)}
    if question:
        same = next((q for q in rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id, HistoryQuestion.status == "proposed")
                     if q.text.lower() == question["text"].lower()), None)
        q = same or HistoryQuestion(encounter_id=enc.id, text=question["text"], original_text=question["text"], reason=question["reason"],
                                    interaction_id=result.id if result else None)
        q.status, q.topic = "authorized", question["topic"]
        q.position = max((a.position for a in rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id)), default=0) + 1
        db.add(q)
        db.flush()
    record(db, "interview.question" if question else "interview.end", user=cur.user, entity="encounter", entity_id=enc.id,
           detail={"topic": question["topic"], "worded_by": "ai" if result else "prepared"} if question else
           {"state": state, "topics": {k: v["state"] for k, v in topics.items()}})
    return _done(db, enc)


def _background(db: Session, enc: Encounter) -> list[str]:
    return [*(c.name for c in rows(db, Condition, Condition.patient_id == enc.patient_id, Condition.status == "active")),
            *(m.drug for m in rows(db, Medication, Medication.patient_id == enc.patient_id, Medication.status.in_(["current", "unverified"])))]
