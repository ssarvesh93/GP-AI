"""Recorded conversations: the transcript, the stored audio, and the material for each summary."""
import io
import json
import wave
from array import array

from sqlalchemy.orm import Session

from .. import assistant
from ..ai.deidentify import scrub
from ..config import get_settings
from ..crypto import decrypt_bytes, encrypt_bytes, sha256
from ..db import new_id
from ..models import (AIInteraction, Allergy, Condition, ConversationSummary, Encounter, LabResult, Medication, MedicationOrder,
                      Patient, PatientSummary, Recording, RecordingPart)
from ..services import current_vitals, dump, heard_medicines_waiting, heard_waiting, names, patient_age, rows

RATE, MAX_SECONDS, QUIET = 16000, 30, 250  # QUIET: peak level below which there is nothing to transcribe
MAX_VISITS = 40


def read_wav(data: bytes) -> tuple[float, bool]:
    """Return (seconds, silent) for 16 kHz mono 16-bit audio. Raises ValueError for anything else."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
                raise ValueError
            frames = w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        raise ValueError from None
    samples = array("h", frames[:len(frames) // 2 * 2])
    seconds = len(samples) / RATE
    if not 0 < seconds <= MAX_SECONDS:
        raise ValueError
    return seconds, max(max(samples), -min(samples)) < QUIET


def _folder(clinic_id: str):
    return get_settings().storage_dir / clinic_id


def store_audio(clinic_id: str, data: bytes) -> str:
    _folder(clinic_id).mkdir(parents=True, exist_ok=True)
    key = new_id()
    (_folder(clinic_id) / key).write_bytes(encrypt_bytes(data))
    return key


def load_audio(clinic_id: str, part: RecordingPart) -> bytes:
    data = decrypt_bytes((_folder(clinic_id) / part.storage_key).read_bytes())
    if sha256(data) != part.checksum:
        raise ValueError("The stored audio failed its integrity check.")
    return data


def remove_audio(clinic_id: str, parts: list[RecordingPart]) -> None:
    for p in parts:
        if p.storage_key:
            (_folder(clinic_id) / p.storage_key).unlink(missing_ok=True)


def join_audio(clinic_id: str, parts: list[RecordingPart]) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        for p in parts:
            with wave.open(io.BytesIO(load_audio(clinic_id, p))) as r:
                w.writeframes(r.readframes(r.getnframes()))
    return out.getvalue()


def parts_of(db: Session, recordings: list[Recording]) -> list[RecordingPart]:
    if not recordings:
        return []
    position = {r.id: i for i, r in enumerate(recordings)}
    found = rows(db, RecordingPart, RecordingPart.recording_id.in_(position))
    return sorted(found, key=lambda p: (position[p.recording_id], p.seq))


def transcript(db: Session, encounter_id: str) -> str:
    """The conversation as every AI task and rule reads it. What was said to or by the assistant is not part of it, also in older recordings."""
    recordings = rows(db, Recording, Recording.encounter_id == encounter_id, Recording.status != "deleted")
    text = "\n".join(p.text for p in parts_of(db, recordings) if p.status == "done" and p.text)
    enc = db.get(Encounter, encounter_id) if text else None
    return assistant.conversation_only(text, sure=not assistant.named(db.get(Patient, enc.patient_id).name)) if enc else text


def current_summary(db: Session, encounter_id: str) -> ConversationSummary | None:
    found = rows(db, ConversationSummary, ConversationSummary.encounter_id == encounter_id, ConversationSummary.status != "replaced")
    return found[-1] if found else None


def _language_before(db: Session, enc: Encounter) -> str:
    """The language of this patient's latest visit that has a recording."""
    from .. import speech, voices
    earlier = rows(db, Recording, Recording.patient_id == enc.patient_id, Recording.encounter_id != enc.id, Recording.status != "deleted")[-3:]
    return voices.patient_language([(p.language, p.text or "") for p in parts_of(db, earlier) if p.storage_key], speech.LANGUAGES)


def listening(db: Session, enc: Encounter) -> dict:
    """Everything the listening panel shows."""
    from .. import speech, voices
    db.flush()
    recordings = rows(db, Recording, Recording.encounter_id == enc.id)
    parts = parts_of(db, recordings)
    summary = current_summary(db, enc.id)
    suggestion = next(iter(rows(db, AIInteraction, AIInteraction.encounter_id == enc.id, AIInteraction.task == "listen",
                                AIInteraction.status == "ok", order=AIInteraction.created_at.desc())), None)
    who = names(db, [summary.reviewed_by] if summary else [])
    made_by = db.get(AIInteraction, summary.interaction_id) if summary else None
    return {
        "revision": enc.revision,
        "heard_waiting": sorted(o.id for o in heard_waiting(db, enc).values()),  # tells the screen that a value was heard
        "heard_medicines": sorted(f"{i['id']} {i['rev']}" for i in heard_medicines_waiting(enc)),
        "patient_language": voices.patient_language([(p.language, p.text or "") for p in parts if p.storage_key], speech.LANGUAGES)
        or _language_before(db, enc) or "en-IN",
        "speech_off": speech.unavailable(),
        "languages": speech.LANGUAGES, "listen_only_languages": speech.LISTEN_ONLY,
        "recordings": [dump(r) | {
            "seconds": round(sum(p.seconds for p in parts if p.recording_id == r.id), 1),
            "has_audio": any(p.storage_key for p in parts if p.recording_id == r.id),
            "parts": [{"id": p.id, "seq": p.seq, "text": p.text or "", "command": p.command or "", "status": p.status, "error": p.error, "typed": not p.storage_key,
                       "language": p.language, "at": p.created_at} for p in parts if p.recording_id == r.id]} for r in recordings],
        "suggestions": {"id": suggestion.id, "at": suggestion.created_at, "provider": suggestion.provider, "model": suggestion.model,
                        **suggestion.output} if suggestion else None,
        "summary": dump(summary) | {"provider": made_by.provider, "reviewed_by_name": who.get(summary.reviewed_by, ""),
                                    "outdated": summary.transcript_hash != sha256(transcript(db, enc.id))} if summary else None,
    }


def whole_record(db: Session, patient: Patient) -> dict:
    """The patient's record as recorded facts, without direct identifiers. Unfinished work is labelled as such."""
    clean = lambda t: scrub(t, patient)  # noqa: E731
    of = lambda m, *w: rows(db, m, m.patient_id == patient.id, *w)  # noqa: E731
    encounters = of(Encounter)
    approved = {s.encounter_id: s for s in of(ConversationSummary, ConversationSummary.status == "approved")}
    visits = []
    for e in encounters[-MAX_VISITS:]:
        orders = rows(db, MedicationOrder, MedicationOrder.encounter_id == e.id)
        visits.append({
            "date": e.created_at.date().isoformat(), "status": "finalized" if e.status == "finalized" else "unfinished, not confirmed",
            "complaint": clean(e.complaint) or "not recorded",
            "duration": f"{e.duration_value} {e.duration_unit}" if e.duration_value is not None else "not recorded",
            "history": clean(e.history) or "not recorded", "examination": clean(e.examination) or "not recorded",
            "vitals": {k: f"{o.value:g} {o.unit}" for k, o in current_vitals(db, e.id).items()} or "not recorded",
            "doctor_diagnosis": clean(e.assessment) or "not recorded", "plan": clean(e.plan) or "not recorded",
            "tests_ordered": clean(e.investigations_ordered) or "none recorded",
            "medicines_prescribed": [" ".join(x for x in (o.drug, o.strength, o.dose, o.frequency, o.duration) if x) for o in orders],
            "follow_up": str(e.follow_up_date or "not set"),
            "reviewed_conversation_summary": {k: clean(v) for k, v in approved[e.id].content.items() if v} if e.id in approved else "none"})
    age = patient_age(patient)
    return {
        "age_years": int(age) if age is not None else "not recorded", "sex": patient.sex,
        "visits_oldest_first": visits, "earlier_visits_left_out": max(0, len(encounters) - MAX_VISITS),
        "long_term_conditions": [f"{clean(c.name)}{f', since {c.onset}' if c.onset else ''} ({c.status}, {c.verification})"
                                 for c in of(Condition, Condition.status != "entered_in_error")],
        "allergies": [f"{clean(a.substance)}{f': {clean(a.reaction)}' if a.reaction else ''} ({a.status})"
                      for a in of(Allergy, Allergy.status != "entered_in_error")] or f"status: {patient.allergy_status}",
        "medicines": [f"{clean(m.drug)} {m.strength} {m.dose} {m.frequency} ({m.status})" for m in of(Medication, Medication.status != "entered_in_error")],
        "reviewed_lab_results": [f"{r.report_date or 'date not recorded'}: {r.analyte} {r.value_text} {r.unit} (report range flag: {r.flag})"
                                 for r in of(LabResult, LabResult.status == "confirmed")][-60:],
        "family_history": clean(patient.family_history) or "not recorded", "social_history": clean(patient.social_history) or "not recorded",
    }


def record_hash(context: dict) -> str:
    return sha256(json.dumps(context, sort_keys=True))


def patient_summary_out(db: Session, s: PatientSummary | None, current_hash: str) -> dict | None:
    if not s:
        return None
    ai = db.get(AIInteraction, s.interaction_id)
    return dump(s, "record_hash") | {"content": assistant.without_itself(s.content), "outdated": s.record_hash != current_hash, "provider": ai.provider, "model": ai.model,
                                     "reviewed_by_name": names(db, [s.reviewed_by]).get(s.reviewed_by, "")}
