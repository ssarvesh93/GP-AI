"""Hearing and choosing the voice for patient questions."""
import re

import httpx

from app import speech, voices
from app.routers import voices as api
from .test_listening import heard  # noqa: F401


def spoken(heard):  # noqa: F811
    return [kw["json"] for path, kw in heard.sent if path == "/text-to-speech"]


def question(doc, visit):
    _, e = visit()
    q = doc("POST", f"/encounters/{e}/questions", {"text": "Any travel?"})["questions"][0]["id"]
    return f"/encounters/{e}/questions/{q}/speech"


def test_every_voice_fits_its_language():
    assert set(voices.CATALOG) == set(speech.LANGUAGES)
    for language, names in voices.CATALOG.items():
        assert len(set(names)) == len(names)
        for v in names:
            assert voices.describe(v)["style"] and voices.model(v) == ("bulbul:v4-flash" if "_" in v else "bulbul:v3")
            assert "_" not in v or v.split("_")[1] == {"od-IN": "or"}.get(language, language[:2])
            assert re.fullmatch(r"[a-z_]+", v)


def test_a_doctor_hears_a_voice_and_chooses_it_for_themselves(doc, other, visit, heard):  # noqa: F811
    api._sound.cache_clear(), api._sentence.cache_clear()
    hindi = next(x for x in doc("GET", "/voices")["languages"] if x["code"] == "hi-IN")
    assert hindi["chosen"] == "ritu_hi_medical"
    pick = {"language": "hi-IN", "voice": "roopa_hi_companion", "pace": 1.0}
    assert doc("POST", "/voices/sample", pick)["audio"]
    n = len(heard.sent)
    doc("POST", "/voices/sample", pick)
    assert len(heard.sent) == n  # hearing it again is free
    assert next(x for x in doc("PUT", "/voices", pick)["languages"] if x["code"] == "hi-IN")["chosen"] == "roopa_hi_companion"
    url = question(doc, visit)
    doc("POST", url, {"language": "hi-IN"})
    assert (spoken(heard)[-1]["speaker"], spoken(heard)[-1]["model"], spoken(heard)[-1]["pace"]) == ("roopa_hi_companion", "bulbul:v4-flash", 1.0)
    doc("POST", url, {"language": "ta-IN"})
    assert (spoken(heard)[-1]["speaker"], spoken(heard)[-1]["model"]) == ("ishita", "bulbul:v3")
    assert next(x for x in other("GET", "/voices")["languages"] if x["code"] == "hi-IN")["chosen"] == "ritu_hi_medical"
    doc("PUT", "/voices", {"language": "ta-IN", "voice": "roopa_hi_companion"}, status=422)
    doc("PUT", "/voices", {"language": "ur-IN", "voice": "priya"}, status=422)


def test_a_withdrawn_voice_does_not_silence_the_question(doc, visit, heard, monkeypatch):  # noqa: F811
    api._sound.cache_clear()
    works = httpx.post
    monkeypatch.setattr(httpx, "post", lambda url, **kw: httpx.Response(400, json={"error": {"message": "speaker"}})
                        if url.endswith("/text-to-speech") and "_" in kw["json"]["speaker"] else works(url, **kw))
    assert doc("POST", question(doc, visit), {"language": "en-IN"})["audio"]
    assert spoken(heard)[-1]["speaker"] == voices.SAFE
    r = doc("POST", "/voices/sample", {"language": "en-IN", "voice": "ritu_en_medical"}, status=502)
    assert "try another one" in r["detail"]


def test_without_a_speech_service_the_app_says_so(doc):
    assert "Speech to text is off" in doc("GET", "/voices")["off"] and doc("GET", "/auth/me")["speech_off"]
    doc("POST", "/voices/sample", {"language": "en-IN", "voice": "ishita"}, status=502)
