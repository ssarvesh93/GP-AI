"""Hearing the voice that speaks to patients."""
import base64
from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException

from .. import speech
from ..schemas import SpeechIn
from ..security import Current, doctor

router = APIRouter(prefix="/voices", tags=["voices"])
SAMPLE = "Hello. I will ask you a few short questions for your doctor. Since when do you have this pain?"


# Kept in memory, so that listening again costs no credit.
@lru_cache(16)
def _sample(language: str) -> tuple[str, str]:
    text = speech.translate(SAMPLE, language)
    return text, base64.b64encode(speech.speak(text, language)).decode()


@router.post("/sample")
def sample(body: SpeechIn, cur: Current = Depends(doctor)):
    """An invented sentence. No patient information is used."""
    if body.language not in speech.LANGUAGES:
        raise HTTPException(422, "This language cannot be spoken aloud yet.")
    try:
        text, audio = _sample(body.language)
    except speech.SpeechError as e:
        raise HTTPException(502, str(e)) from None
    return {"text": text, "audio": audio}
