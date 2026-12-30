"""Drishti, the doctor's voice assistant. The screen carries out what this finds, and asks the doctor before anything is saved."""
import base64
from functools import lru_cache

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .. import assistant, speech
from ..ai.deidentify import scrub
from ..ai.gateway import run_task
from ..audit import record
from ..clinical import conversation, spoken
from ..config import feature_on, get_settings
from ..messaging import clinic_today
from ..models import Encounter, Patient, PrivacyRecord
from ..schemas import DrishtiSay, DrishtiStart
from ..security import Current, doctor, get_db, get_or_404
from ..services import offer_heard, open_encounter

router = APIRouter(tags=["drishti"])


def heed(db: Session, enc: Encounter, cur: Current, text: str, awake: bool) -> tuple[str, list[assistant.Command]]:
    """What is left for the conversation, and the commands. Words the rules do not know go to the AI, which only chooses from the list."""
    if not feature_on("drishti"):
        return text, []
    asking = bool(enc.question_mode)
    patient = get_or_404(db, Patient, enc.patient_id)
    sure = not assistant.named(patient.name)
    rest, commands = assistant.take(text, awake=awake, asking=asking, sure=sure, today=clinic_today(cur.clinic))
    unknown = [c for c in commands if c.name == "unknown"]
    if unknown and get_settings().ai_provider != "builtin":
        c = unknown[0]
        result = run_task(db, enc, cur, "command", context={"words": scrub(c.said[:500], patient)})
        name, _, arg = (result.output or {}).get("command", "none").partition(":")
        if result.status == "ok" and name != "none":
            new = assistant.Command(name, arg, assistant._tidy(c.said) if name == "write" else "", c.said)
            commands = [new if x is c else x for x in commands]
            if name not in assistant.KEPT:
                at = rest.rfind(c.said.strip())
                rest = " ".join((rest[:at].rstrip().rsplit(None, 1)[0] if len(rest[:at].split()) > 1 else "", rest[at + len(c.said.strip()):])).strip() if at >= 0 else rest
    return rest, commands


def out(commands: list[assistant.Command]) -> list[dict]:
    return [{"name": c.name, "arg": c.arg, "text": c.text, "said": c.said} for c in commands]


@router.post("/encounters/{encounter_id}/drishti/start")
def start(encounter_id: str, body: DrishtiStart, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Voice commands without a recording. The patient agreed that software listens."""
    if not feature_on("drishti"):
        raise HTTPException(409, "Drishti is switched off for now. Every step also works with the buttons.")
    if reason := speech.unavailable():
        raise HTTPException(409, reason)
    enc = get_or_404(db, Encounter, encounter_id, "Consultation")
    db.add(PrivacyRecord(patient_id=enc.patient_id, kind="recording_agreement", notice_version=cur.clinic.privacy_notice_version, status="granted",
                         detail="Voice commands only, nothing recorded", recorded_by=cur.user.id))
    record(db, "drishti.start", user=cur.user, entity="encounter", entity_id=enc.id)
    db.commit()
    return {"ok": True}


@router.post("/encounters/{encounter_id}/drishti/hear")
def hear(encounter_id: str, awake: bool = False, file: UploadFile = File(), cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Listens for a command while nothing is being recorded. Neither the sound nor other words are kept."""
    from .heard_medicines import fill
    enc = open_encounter(db, encounter_id, "draft", "under_review")
    data = file.file.read(2_000_000)
    try:
        _, silent = conversation.read_wav(data)
    except ValueError:
        raise HTTPException(415, "This audio could not be read.") from None
    if silent or not feature_on("drishti"):
        return {"drishti": []}
    db.commit()  # release locks while waiting for the provider
    try:
        text, _ = speech.transcribe(data, "unknown")
    except speech.SpeechError as e:
        raise HTTPException(502, str(e)) from None
    enc = open_encounter(db, encounter_id, "draft", "under_review")
    _, commands = heed(db, enc, cur, text, awake)
    if enc.status == "draft":
        for c in commands:  # no conversation is kept that these could be found in later
            if c.name == "prescribe" and feature_on("spoken_medicines"):
                fill(db, enc.id, cur, scrub(c.said, get_or_404(db, Patient, enc.patient_id)))
            if c.name == "values" and feature_on("spoken_values"):
                offer_heard(db, enc, cur, {r.vital: r for r in spoken.find(c.said)})
    db.commit()
    return {"drishti": out(commands)}


@lru_cache(120)
def _sound(text: str) -> str:
    return base64.b64encode(speech.speak(text, "en-IN")).decode()


@router.post("/drishti/say")
def say(body: DrishtiSay, cur: Current = Depends(doctor)):
    try:
        return {"audio": _sound(body.text)}
    except speech.SpeechError as e:
        raise HTTPException(502, str(e)) from None
