"""Recorded conversations, live suggestions and summaries."""
import base64

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from sqlalchemy import delete, update
from sqlalchemy.orm import Session

from .. import assistant, speech
from ..ai.builtin import statements
from ..ai.deidentify import scrub
from ..ai.gateway import run_task
from ..audit import record
from ..clinical import conversation, safety, spoken
from ..clinical.conversation import current_summary, listening, parts_of, patient_summary_out, record_hash, transcript, whole_record
from ..config import feature_on
from ..crypto import sha256
from ..db import utcnow
from ..models import (AIInteraction, ConversationSummary, Encounter, HistoryQuestion, Observation, Patient, PatientSummary, PrivacyRecord, Recording,
                      RecordingPart)
from ..schemas import VITALS, AskIn, LineIn, PhraseIn, Reason, RecordingStart, SpeechIn, SummaryEdit, SummaryRequest
from ..security import Current, doctor, get_db, get_or_404
from ..services import HEARD, heard_waiting, offer_heard, open_encounter, patient_age, rows, workspace

router = APIRouter(tags=["listening"])
MAX_PARTS = 2000
LIVE_CHARS, FULL_CHARS = 12_000, 120_000  # how much of a transcript is sent for suggestions and for a summary


def _done(db: Session, enc: Encounter) -> dict:
    out = listening(db, enc)
    db.commit()
    return out


def _recording(db: Session, recording_id: str) -> tuple[Recording, Encounter]:
    rec = get_or_404(db, Recording, recording_id, "Recording")
    return rec, get_or_404(db, Encounter, rec.encounter_id, "Consultation")


@router.get("/encounters/{encounter_id}/listening")
def read(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    return _done(db, get_or_404(db, Encounter, encounter_id, "Consultation"))


# --- Recording --------------------------------------------------------------------------------

@router.post("/encounters/{encounter_id}/recordings", status_code=201)
def start(encounter_id: str, body: RecordingStart, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    if not feature_on("listening"):
        raise HTTPException(409, "Listening is switched off for now. You can go on with your own notes.")
    enc = open_encounter(db, encounter_id)
    for old in rows(db, Recording, Recording.encounter_id == enc.id, Recording.status == "recording"):
        old.status, old.stopped_at = "stopped", utcnow()  # left open by a closed window
    rec = Recording(encounter_id=enc.id, patient_id=enc.patient_id, language=body.language, started_by=cur.user.id)
    db.add(rec)
    db.flush()
    db.add(PrivacyRecord(patient_id=enc.patient_id, kind="recording_agreement", notice_version=cur.clinic.privacy_notice_version,
                         status="granted", detail="Conversation recorded and turned into text", recorded_by=cur.user.id))
    record(db, "recording.start", user=cur.user, entity="recording", entity_id=rec.id, detail={"language": body.language})
    return _done(db, enc) | {"recording_id": rec.id}


def _listen_for_values(db: Session, enc: Encounter, cur: Current, readings: dict) -> None:
    """Fills in measurements that were spoken, for the doctor to save."""
    if not readings or not feature_on("spoken_values"):
        return
    db.expire_all()
    enc = db.get(Encounter, enc.id)
    if enc.status == "draft":
        offer_heard(db, enc, cur, readings)
        db.commit()


def _new_values(db: Session, rec: Recording, seq: int) -> dict:
    """Measurements completed by this piece. The piece before it is read too, because a sentence can be cut in two."""
    parts = {p.seq: p.text or "" for p in rows(db, RecordingPart, RecordingPart.recording_id == rec.id, RecordingPart.status == "done")}
    return spoken.new_readings(parts.get(seq - 1, "") if seq <= MAX_PARTS else "", parts.get(seq, ""))


def _transcribe(db: Session, part: RecordingPart, data: bytes, language: str, heed=None) -> list[dict]:
    """The audio is already saved, so a failure here loses nothing and can be tried again."""
    new, commands = {"status": "waiting", "error": speech.unavailable()}, []
    if not new["error"]:
        db.commit()  # release locks while waiting for the provider
        try:
            text, found = speech.transcribe(data, language)
            if heed and text:
                text, commands = heed(text)
            new = {"status": "done" if text else "silent", "text": text or None, "language": found[:10], "error": "",
                   "command": "\n".join(c["said"] for c in commands if c["said"] and c["name"] not in (*assistant.KEPT, "unknown", "wake"))[:2000] or None}
        except speech.SpeechError as e:
            new = {"status": "failed", "error": str(e)[:300]}
    # An update by id: if the recording was deleted meanwhile, nothing is written back.
    db.execute(update(RecordingPart).where(RecordingPart.id == part.id).values(**new).execution_options(synchronize_session=False))
    return commands


@router.post("/recordings/{recording_id}/parts")
def add_part(recording_id: str, seq: int = Query(ge=1, le=MAX_PARTS), drishti: bool = False, awake: bool = False, file: UploadFile = File(), cur: Current = Depends(doctor),
             db: Session = Depends(get_db)):
    rec, enc = _recording(db, recording_id)
    data = file.file.read(2_000_000)
    try:
        seconds, silent = conversation.read_wav(data)
    except ValueError:
        raise HTTPException(415, "This audio could not be read.") from None
    checksum = sha256(data)
    old = next(iter(rows(db, RecordingPart, RecordingPart.recording_id == rec.id, RecordingPart.seq == seq)), None)
    if old and old.checksum == checksum:
        return _done(db, enc)  # the same piece sent again after a lost reply
    if old:
        raise HTTPException(409, "A different piece of audio is already saved at this position.")
    if rec.status == "deleted" or enc.status != "draft":
        raise HTTPException(409, "This recording is closed.")
    part = RecordingPart(recording_id=rec.id, seq=seq, checksum=checksum, seconds=seconds, status="silent" if silent else "waiting",
                         storage_key=conversation.store_audio(cur.clinic.id, data))
    db.add(part)
    db.commit()
    commands = []
    if not silent:
        commands = _transcribe(db, part, data, rec.language, (lambda text: _heed(db, enc, cur, text, awake)) if drishti else None)
        db.commit()
        _listen_for_values(db, enc, cur, _new_values(db, rec, seq))
    db.expire_all()
    return _done(db, enc) | {"drishti": commands}


def _heed(db: Session, enc: Encounter, cur: Current, text: str, awake: bool) -> tuple[str, list[dict]]:
    from .drishti import heed, out
    rest, commands = heed(db, enc, cur, text, awake)
    return rest, out(commands)


@router.post("/recordings/{recording_id}/lines")
def add_line(recording_id: str, body: LineIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """A line typed by the doctor, for something the microphone missed."""
    rec, enc = _recording(db, recording_id)
    open_encounter(db, enc.id)
    if rec.status == "deleted":
        raise HTTPException(409, "This recording was deleted.")
    text = body.text
    if speech.not_english(text) and not speech.unavailable():
        try:
            text = speech.to_english(text)
        except speech.SpeechError as e:
            raise HTTPException(502, f"The line could not be translated into English. {e}") from None
    # Typed lines count down from the top, so they never take the number of a piece of audio on its way.
    used = [p.seq for p in rows(db, RecordingPart, RecordingPart.recording_id == rec.id, RecordingPart.seq > MAX_PARTS)]
    seq = max(used, default=MAX_PARTS) + 1
    db.add(RecordingPart(recording_id=rec.id, seq=seq, text=text, status="done", language="en-IN"))
    record(db, "recording.line", user=cur.user, entity="recording", entity_id=rec.id)
    db.commit()
    _listen_for_values(db, enc, cur, _new_values(db, rec, seq))
    return _done(db, enc)


@router.post("/recordings/{recording_id}/stop")
def stop(recording_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    rec, enc = _recording(db, recording_id)
    if rec.status == "recording":
        rec.status, rec.stopped_at = "stopped", utcnow()
        parts = parts_of(db, [rec])
        record(db, "recording.stop", user=cur.user, entity="recording", entity_id=rec.id,
               detail={"seconds": round(sum(p.seconds for p in parts)), "pieces": len(parts)})
    return _done(db, enc)


def _late(text: str) -> tuple[str, list[dict]]:
    """A command that is understood only now is not carried out any more, but it does not belong in the conversation either."""
    rest, commands = assistant.take(text, sure=False) if feature_on("drishti") else (text, [])
    return rest, [{"name": c.name, "said": c.said} for c in commands]


@router.post("/recordings/{recording_id}/transcribe")
def transcribe_again(recording_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Turns up to five saved pieces that have no text yet into text. The screen calls this until none are left."""
    rec, enc = _recording(db, recording_id)
    open_encounter(db, enc.id)
    if reason := speech.unavailable():
        raise HTTPException(409, reason)
    for p in [p for p in parts_of(db, [rec]) if p.storage_key and p.status in ("waiting", "failed")][:5]:
        seq = p.seq
        _transcribe(db, p, conversation.load_audio(cur.clinic.id, p), rec.language, _late)
        db.commit()
        _listen_for_values(db, enc, cur, _new_values(db, rec, seq))
    db.expire_all()
    return _done(db, enc)


@router.get("/recordings/{recording_id}/audio")
def audio(recording_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    rec, _ = _recording(db, recording_id)
    parts = [p for p in parts_of(db, [rec]) if p.storage_key]
    if not parts:
        raise HTTPException(404, "There is no audio in this recording.")
    try:
        data = conversation.join_audio(cur.clinic.id, parts)
    except (OSError, ValueError):
        raise HTTPException(500, "Part of the stored audio is missing or damaged.") from None
    record(db, "recording.listen", user=cur.user, entity="recording", entity_id=rec.id)
    db.commit()
    return Response(data, media_type="audio/wav")


@router.post("/recordings/{recording_id}/delete")
def remove(recording_id: str, body: Reason, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Removes the audio, its text, and the summary drawn from it, for example when the patient changes their mind.

    What the doctor has already written in the consultation stays.
    """
    rec, enc = _recording(db, recording_id)
    parts = parts_of(db, [rec])
    db.execute(delete(RecordingPart).where(RecordingPart.recording_id == rec.id).execution_options(synchronize_session=False))
    rec.status, rec.stopped_at, rec.deleted_reason = "deleted", rec.stopped_at or utcnow(), body.reason
    db.execute(delete(ConversationSummary).where(ConversationSummary.encounter_id == enc.id).execution_options(synchronize_session=False))
    db.execute(update(AIInteraction).where(AIInteraction.encounter_id == enc.id, AIInteraction.task.in_(["listen", "conversation", "medicines"]))
               .values(output=None, status="deleted").execution_options(synchronize_session=False))
    for o in heard_waiting(db, enc).values():  # nobody saved these
        o.verification, o.replaced_at = "not_used", utcnow()
    enc.heard_medicines = None  # saved medicines stay in the prescription
    db.flush()
    db.execute(update(Observation).where(Observation.encounter_id == enc.id, Observation.source == HEARD).values(heard=None)
               .execution_options(synchronize_session=False))  # values the doctor saved stay, the patient's words do not
    db.add(PrivacyRecord(patient_id=enc.patient_id, kind="recording_agreement", notice_version=cur.clinic.privacy_notice_version,
                         status="withdrawn", detail="Recording deleted", recorded_by=cur.user.id))
    record(db, "recording.delete", user=cur.user, entity="recording", entity_id=rec.id, detail={"pieces": len(parts)})
    db.commit()
    conversation.remove_audio(cur.clinic.id, parts)
    db.expire_all()
    return _done(db, enc)


# --- Live suggestions -------------------------------------------------------------------------

def _heard(db: Session, enc: Encounter, required: bool = True) -> tuple[str, Patient]:
    patient = get_or_404(db, Patient, enc.patient_id)
    text = transcript(db, enc.id)
    if required and not text.strip():
        raise HTTPException(422, "Nothing has been turned into text yet.")
    return scrub(text, patient), patient


@router.post("/encounters/{encounter_id}/listening/suggest")
def suggest(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    heard, patient = _heard(db, enc)
    result = run_task(db, enc, cur, "listen", heard=heard[-LIVE_CHARS:])
    if result.status != "ok":
        db.commit()
        raise HTTPException(502, result.error)
    # The fixed safety rules read the whole conversation as well, whichever AI is in use.
    found = safety.evaluate(safety.Facts(age=patient_age(patient), sex=patient.sex, text=statements(heard)))
    result.output = result.output | {"warning_signs": [
        {"text": rule.title, "reason": f"{finding}. {rule.action}"} for rule, finding in found] + result.output["warning_signs"]}
    readings = _missed_values(db, enc, result.output.get("measurements", []), heard)
    db.commit()
    _listen_for_values(db, enc, cur, readings)
    return _done(db, enc)


def _missed_values(db: Session, enc: Encounter, measurements: list[dict], heard: str) -> dict:
    """Measurements the AI noticed in unusual wording. They only fill a gap: a type that ever had a value here is left alone,
    so a value the doctor removed or corrected does not come back."""
    known = {o.type for o in rows(db, Observation, Observation.encounter_id == enc.id)}
    out = {}
    for m in measurements:
        value = round((m["value"] - 32) * 5 / 9, 1) if m["name"] == "temperature" and m["value"] > 45 else m["value"]
        _, low, high = VITALS[m["name"]]
        if m["name"] not in known and low <= value <= high and spoken.confirmed_by(m["quote"], m["value"], heard):
            out[m["name"]] = spoken.Reading(m["name"], value, m["quote"][:300], 0)
    if ("systolic" in out) != ("diastolic" in out) or out.get("systolic", (0, 1))[1] <= out.get("diastolic", (0, 0))[1]:
        out.pop("systolic", None), out.pop("diastolic", None)
    return out


@router.post("/encounters/{encounter_id}/listening/ask")
def ask(encounter_id: str, body: AskIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """The doctor allows chosen questions. With `ask_patient`, a small window opens and GP-AI asks them."""
    enc = open_encounter(db, encounter_id)
    ai = get_or_404(db, AIInteraction, body.interaction_id, "Suggestion")
    if ai.encounter_id != enc.id or ai.task != "listen" or ai.status != "ok":
        raise HTTPException(404, "Suggestion not found.")
    offered = ai.output["questions"]
    if max(body.indexes) >= len(offered):
        raise HTTPException(404, "Suggestion not found.")
    existing = {q.text.lower(): q for q in rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id)}
    position = max((q.position for q in existing.values()), default=0)
    for i in dict.fromkeys(body.indexes):
        q = existing.get(offered[i]["text"].lower())
        if q:
            q.status = "authorized"
            continue
        position += 1
        db.add(HistoryQuestion(encounter_id=enc.id, interaction_id=ai.id, text=offered[i]["text"], original_text=offered[i]["text"],
                               reason=offered[i]["reason"], status="authorized", position=position))
    if body.ask_patient:
        enc.question_mode = True
    record(db, "question.allow", user=cur.user, entity="encounter", entity_id=enc.id,
           detail={"count": len(set(body.indexes)), "asked_by": "software" if body.ask_patient else "doctor"})
    db.flush()
    out = workspace(db, enc)
    db.commit()
    return out


@router.post("/encounters/{encounter_id}/questions/{question_id}/speech")
def say(encounter_id: str, question_id: str, body: SpeechIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """The question in the patient's language, as text and as speech. Only a question the doctor has allowed."""
    q = get_or_404(db, HistoryQuestion, question_id, "Question")
    if q.encounter_id != encounter_id or q.status != "authorized":
        raise HTTPException(404, "Question not found.")
    if body.language not in speech.LANGUAGES:
        raise HTTPException(422, "This language cannot be spoken aloud yet.")
    patient = get_or_404(db, Patient, get_or_404(db, Encounter, encounter_id, "Consultation").patient_id)
    text = scrub(q.text, patient)
    db.commit()
    try:
        text = speech.translate(text, body.language)
        sound = base64.b64encode(speech.speak(text, body.language)).decode()
    except speech.SpeechError as e:
        raise HTTPException(502, str(e)) from None
    return {"text": text, "audio": sound}


# The patient does not see the screen, so these are spoken in the patient's language as well.
PHRASES = {"silent": "Sorry, I could not hear you.", "unclear": "Sorry, I did not understand you. Please say it again.",
           "thanks": "Thank you. The doctor will go on now.", "alert": "Thank you. The doctor will talk with you now."}
_phrases: dict[tuple[str, str], dict] = {}


@router.post("/encounters/{encounter_id}/phrases/speech")
def say_phrase(encounter_id: str, body: PhraseIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """One of a few fixed sentences between the questions. They hold nothing about the patient, so the sound is kept and used again."""
    get_or_404(db, Encounter, encounter_id, "Consultation")
    if body.key not in PHRASES or body.language not in speech.LANGUAGES:
        raise HTTPException(422, "This cannot be spoken.")
    if (at := (body.key, body.language)) not in _phrases:
        try:
            text = speech.translate(PHRASES[body.key], body.language)
            _phrases[at] = {"text": text, "audio": base64.b64encode(speech.speak(text, body.language)).decode()}
        except speech.SpeechError as e:
            raise HTTPException(502, str(e)) from None
    return _phrases[at]


# --- Summary of the conversation --------------------------------------------------------------

TITLES = ("symptoms", "denied", "background", "advice", "unclear")


@router.post("/encounters/{encounter_id}/listening/summary")
def summarise(encounter_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    if rows(db, Recording, Recording.encounter_id == enc.id, Recording.status == "recording"):
        raise HTTPException(409, "Stop the recording first.")
    heard, _ = _heard(db, enc)
    basis = sha256(transcript(db, enc.id))
    result = run_task(db, enc, cur, "conversation", heard=heard[-FULL_CHARS:])
    if result.status != "ok":
        db.commit()
        raise HTTPException(502, result.error)
    out = assistant.without_itself(result.output)
    content = {"summary": out["summary"]} | {k: "\n".join(f"- {x}" for x in out[k]) for k in TITLES}
    if len(heard) > FULL_CHARS:
        content["unclear"] = "- The conversation was very long, so its beginning is not covered.\n" + content["unclear"]
    if old := current_summary(db, enc.id):
        old.status = "replaced"
    db.add(ConversationSummary(encounter_id=enc.id, patient_id=enc.patient_id, interaction_id=result.id, content=content, transcript_hash=basis))
    return _done(db, enc)


@router.put("/encounters/{encounter_id}/listening/summary")
def edit_summary(encounter_id: str, body: SummaryEdit, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    s = current_summary(db, enc.id)
    if not s or set(body.content) != set(s.content):
        raise HTTPException(409, "The summary has changed. Reload the page.")
    s.edited = s.edited or body.content != s.content
    s.content = body.content
    s.status, s.reviewed_by, s.reviewed_at = ("approved", cur.user.id, utcnow()) if body.approve else ("draft", None, None)
    record(db, "summary.approve" if body.approve else "summary.edit", user=cur.user, entity="conversation_summary", entity_id=s.id,
           detail={"edited": s.edited})
    return _done(db, enc)


# --- Summary of the whole record --------------------------------------------------------------

def _latest(db: Session, patient_id: str) -> PatientSummary | None:
    found = rows(db, PatientSummary, PatientSummary.patient_id == patient_id)
    return found[-1] if found else None


@router.get("/patients/{patient_id}/summary")
def read_patient_summary(patient_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    p = get_or_404(db, Patient, patient_id, "Patient")
    return {"summary": patient_summary_out(db, _latest(db, p.id), record_hash(whole_record(db, p)))}


@router.post("/patients/{patient_id}/summary")
def summarise_patient(patient_id: str, body: SummaryRequest, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Returns the stored summary while the record is unchanged. Otherwise writes and stores a new one."""
    p = get_or_404(db, Patient, patient_id, "Patient")
    context = whole_record(db, p)
    basis, latest = record_hash(context), _latest(db, p.id)
    if not latest or latest.record_hash != basis or body.refresh:
        encounters = rows(db, Encounter, Encounter.patient_id == p.id)
        if not encounters:
            raise HTTPException(422, "There is nothing to summarise until the first consultation.")
        result = run_task(db, encounters[-1], cur, "patient", context=context)
        if result.status != "ok":
            db.commit()
            raise HTTPException(502, result.error)
        latest = PatientSummary(patient_id=p.id, interaction_id=result.id, content=assistant.without_itself(result.output), record_hash=basis)
        db.add(latest)
        db.flush()
    record(db, "summary.view", user=cur.user, entity="patient", entity_id=p.id)
    out = {"summary": patient_summary_out(db, latest, basis)}
    db.commit()
    return out


@router.post("/patients/{patient_id}/summary/{summary_id}/review")
def review_patient_summary(patient_id: str, summary_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    p = get_or_404(db, Patient, patient_id, "Patient")
    s = get_or_404(db, PatientSummary, summary_id, "Summary")
    if s.patient_id != p.id:
        raise HTTPException(404, "Summary not found.")
    s.reviewed_by, s.reviewed_at = cur.user.id, utcnow()
    record(db, "summary.review", user=cur.user, entity="patient_summary", entity_id=s.id)
    out = {"summary": patient_summary_out(db, s, record_hash(whole_record(db, p)))}
    db.commit()
    return out
