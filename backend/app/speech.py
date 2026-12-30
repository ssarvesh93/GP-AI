"""Speech in and out through Sarvam AI: speech to English text, translation, and a spoken voice.

Request shapes follow Sarvam's official Python package (sarvamai 0.1.52).
Audio leaves this computer only when AI_PROVIDER is a real provider and SARVAM_API_KEY is set.
"""
import base64
import json
import re

import httpx

from . import assistant, credit, voices
from .config import feature_on, get_settings

BASE = "https://api.sarvam.ai"
# Languages that can be both understood and spoken aloud.
LANGUAGES = {"en-IN": "English", "hi-IN": "Hindi", "bn-IN": "Bengali", "gu-IN": "Gujarati", "kn-IN": "Kannada", "ml-IN": "Malayalam",
             "mr-IN": "Marathi", "od-IN": "Odia", "pa-IN": "Punjabi", "ta-IN": "Tamil", "te-IN": "Telugu"}
# Languages that can be understood only.
LISTEN_ONLY = {"kok-IN": "Konkani", "ur-IN": "Urdu", "as-IN": "Assamese", "ne-IN": "Nepali", "ks-IN": "Kashmiri", "sd-IN": "Sindhi",
               "sa-IN": "Sanskrit", "sat-IN": "Santali", "mni-IN": "Manipuri", "brx-IN": "Bodo", "mai-IN": "Maithili", "doi-IN": "Dogri"}


class SpeechError(Exception):
    """Carries a message that is safe to show to the doctor. `refused`: the service did not accept what was asked, such as a voice."""

    def __init__(self, message: str, refused: bool = False):
        super().__init__(message)
        self.refused = refused


def unavailable() -> str:
    """Why speech is off, or an empty string when it is on."""
    cfg = get_settings()
    if cfg.ai_provider == "builtin":
        return "Speech to text is off, because the app is using its built-in demonstration. Set AI_PROVIDER=sarvam and SARVAM_API_KEY in backend/.env."
    if not cfg.sarvam_api_key:
        return "Speech to text needs SARVAM_API_KEY in backend/.env."
    return ""


def _post(path: str, **kw) -> dict:
    if reason := unavailable():
        raise SpeechError(reason)
    cfg = get_settings()
    r = None
    for _ in range(2):
        try:
            r = httpx.post(BASE + path, headers={"api-subscription-key": cfg.sarvam_api_key}, timeout=cfg.ai_timeout_seconds, **kw)
        except httpx.TimeoutException:
            raise SpeechError("The speech service took too long to respond.") from None
        except httpx.HTTPError:
            raise SpeechError("The speech service could not be reached.") from None
        if r.status_code not in (408, 429, 500, 502, 503, 504):
            break
    known = {401: "The speech service rejected the API key.", 403: "The speech service rejected the API key.",
             408: "The speech service took too long to respond.", 504: "The speech service took too long to respond.",
             429: "The speech service is busy. Try again shortly."}
    if credit.sarvam_refused(r):
        credit.report("sarvam", True)
        raise SpeechError(credit.MESSAGE)
    if r.status_code != 200:
        raise SpeechError(known.get(r.status_code, f"The speech service returned an error ({r.status_code})."), r.status_code in (400, 404, 422))
    credit.report("sarvam", False)
    try:
        return r.json()
    except ValueError:
        raise SpeechError("The speech service sent an unreadable answer.") from None


KEYTERMS = json.dumps(["Drishti"])  # helps the service to hear the assistant's name


def transcribe(wav: bytes, language: str = "unknown") -> tuple[str, str]:
    """Up to 30 seconds of speech in any supported language, returned as (English text, detected language)."""
    model = get_settings().sarvam_speech_model
    form = {"model": model, "mode": "translate", "language_code": language}
    hint = {"keyterms": KEYTERMS} if model == "saaras:v4" and feature_on("drishti") else {}

    def ask(more: dict) -> tuple[str, str]:
        data = _post("/speech-to-text", files={"file": ("speech.wav", wav, "audio/wav")}, data=form | more)
        if not isinstance(data.get("transcript"), str):
            raise SpeechError("The speech service sent an unreadable answer.")
        return data["transcript"].strip(), data.get("language_code") or language

    text, found = ask(hint)
    # The hint can make the service write the name for a fan or a cough. The name alone counts only if it is also heard without the hint.
    if hint and assistant.only_name(text) and not assistant.only_name(ask({})[0]):
        return "", found
    return text, found


def translate(text: str, language: str) -> str:
    if language == "en-IN":
        return text
    data = _post("/translate", json={"input": text[:2000], "source_language_code": "en-IN", "target_language_code": language,
                                     "model": "sarvam-translate:v1", "mode": "formal"})
    if not data.get("translated_text"):
        raise SpeechError("The question could not be translated.")
    return data["translated_text"]


_INDIAN, _ARABIC = re.compile(r"[\u0900-\u0DFF\u1C50-\u1C7F\uABC0-\uABFF]"), re.compile(r"[\u0600-\u06FF]")


def not_english(text: str) -> bool:
    """True when the text has letters of an Indian language or Urdu. Indian languages typed in English letters are not noticed here."""
    return bool(_INDIAN.search(text) or _ARABIC.search(text))


def to_english(text: str) -> str:
    """The language is found by the service. Text that is English already comes back as it is."""
    model, source, size = ("sarvam-translate:v1", "ur-IN", 1900) if _ARABIC.search(text) else ("mayura:v1", "auto", 900)
    out = []
    for piece in re.findall(rf"(?s).{{1,{size}}}(?=\s|$)|.{{{size}}}", text.strip()):
        try:
            data = _post("/translate", json={"input": piece.strip(), "source_language_code": source, "target_language_code": "en-IN", "model": model, "mode": "formal"})
        except SpeechError as e:
            if e.refused and not not_english(piece):
                out.append(piece.strip())  # the service refuses to translate English into English
                continue
            raise
        if not data.get("translated_text"):
            raise SpeechError("The text could not be translated.")
        out.append(data["translated_text"].strip())
    return " ".join(out)


def speak(text: str, language: str) -> bytes:
    ask = lambda v: _post("/text-to-speech", json={"text": text[:2500], "language_code": language, "model": voices.model(v), "speaker": v,  # noqa: E731
                                                   "pace": voices.PACE, "enable_preprocessing": True})
    voice = voices.VOICES[language]
    try:
        data = ask(voice)
    except SpeechError as e:
        if not e.refused or voice == voices.ANY_LANGUAGE:
            raise
        data = ask(voices.ANY_LANGUAGE)
    try:
        return base64.b64decode(data["audios"][0], validate=True)
    except (KeyError, IndexError, TypeError, ValueError):
        raise SpeechError("The question could not be spoken.") from None
