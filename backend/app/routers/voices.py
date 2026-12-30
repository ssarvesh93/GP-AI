"""Listening to the voices, and choosing the one that speaks to patients."""
import base64
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import speech, voices
from ..audit import record
from ..schemas import VoiceChoice
from ..security import Current, doctor, get_db

router = APIRouter(prefix="/voices", tags=["voices"])
SAMPLE = "Hello. I will ask you a few short questions for your doctor. Since when do you have this pain?"


@router.get("")
def read(cur: Current = Depends(doctor)):
    saved = cur.membership.voice
    return {"off": speech.unavailable(), "pace": (saved or {}).get("pace", voices.PACE), "languages": [
        {"code": code, "name": name, "chosen": voices.chosen(saved, code)[0], "voices": [voices.describe(v) for v in voices.CATALOG[code]]}
        for code, name in speech.LANGUAGES.items()]}


def _check(body: VoiceChoice) -> None:
    if body.voice not in voices.CATALOG.get(body.language, ()):
        raise HTTPException(422, "This voice is not offered for this language.")


@router.put("")
def choose(body: VoiceChoice, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Only for the signed-in doctor. Colleagues keep their own choice."""
    _check(body)
    saved = cur.membership.voice or {}
    cur.membership.voice = {"voices": saved.get("voices", {}) | {body.language: body.voice}, "pace": body.pace}
    record(db, "voice.change", user=cur.user, entity="user", entity_id=cur.user.id, detail={"language": body.language, "voice": body.voice, "pace": body.pace})
    db.commit()
    return read(cur)


# Kept in memory, so that listening again costs no credit.
@lru_cache(64)
def _sentence(language: str) -> str:
    return speech.translate(SAMPLE, language)


@lru_cache(40)
def _sound(language: str, voice: str, pace: float) -> str:
    return base64.b64encode(speech.speak(_sentence(language), language, voice, pace, strict=True)).decode()


@router.post("/sample")
def sample(body: VoiceChoice, cur: Current = Depends(doctor)):
    """An invented sentence. No patient information is used."""
    _check(body)
    try:
        return {"text": _sentence(body.language), "audio": _sound(body.language, body.voice, body.pace)}
    except speech.SpeechError as e:
        raise HTTPException(502, "Sarvam does not offer this voice at the moment. Please try another one." if e.refused else str(e)) from None
