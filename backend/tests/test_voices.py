"""The voice for patients: one per language, found without the doctor."""
import httpx

from app import speech, voices
from app.routers import voices as api
from .test_listening import heard, record, sound  # noqa: F401


def spoken(heard):  # noqa: F811
    return [kw["json"] for path, kw in heard.sent if path == "/text-to-speech"]


def test_every_language_has_its_own_voice():
    assert set(voices.VOICES) == set(speech.LANGUAGES)
    for language, v in voices.VOICES.items():
        assert "_" not in v or v.split("_")[1] == {"od-IN": "or"}.get(language, language[:2])
        assert voices.model(v) == ("bulbul:v4-flash" if "_" in v else "bulbul:v3")


def test_the_language_follows_the_patient():
    find = lambda *p: voices.patient_language(list(p), speech.LANGUAGES)  # noqa: E731
    long = "I have had fever and cough for three days"
    assert find() == "" and find(("en-IN", long)) == "en-IN"
    assert find(("en-IN", long), ("hi-IN", long)) == "hi-IN"  # the doctor mixes in English
    assert find(*[("en-IN", long)] * 6, ("hi-IN", "Yes")) == "en-IN"  # one stray word
    assert find(("hi-IN", long), ("ta-IN", long), ("ta-IN", long)) == "ta-IN"
    assert find(*[("hi-IN", long)] * 5, *[("ta-IN", long)] * 12) == "ta-IN"
    assert find(("ur-IN", long)) == "hi-IN" and find(("unknown", long)) == ""


def test_the_question_is_spoken_in_the_voice_of_the_language(doc, visit, heard):  # noqa: F811
    p, e = visit()
    assert doc("GET", f"/encounters/{e}/listening")["patient_language"] == "en-IN"
    record(doc, e, sound())
    assert doc("GET", f"/encounters/{e}/listening")["patient_language"] == "hi-IN"
    later = doc("POST", "/encounters", {"patient_id": p})
    later = later.get("encounter", later)["id"]
    assert doc("GET", f"/encounters/{later}/listening")["patient_language"] == "hi-IN"  # known from the last visit
    q = doc("POST", f"/encounters/{e}/questions", {"text": "Any travel?"})["questions"][0]["id"]
    for language, voice in voices.VOICES.items():
        doc("POST", f"/encounters/{e}/questions/{q}/speech", {"language": language})
        assert (spoken(heard)[-1]["speaker"], spoken(heard)[-1]["model"]) == (voice, voices.model(voice))


def test_a_withdrawn_voice_does_not_silence_the_question(doc, visit, heard, monkeypatch):  # noqa: F811
    works = httpx.post
    monkeypatch.setattr(httpx, "post", lambda url, **kw: httpx.Response(400, json={"error": {"message": "speaker"}})
                        if url.endswith("/text-to-speech") and "_" in kw["json"]["speaker"] else works(url, **kw))
    _, e = visit()
    q = doc("POST", f"/encounters/{e}/questions", {"text": "Any travel?"})["questions"][0]["id"]
    assert doc("POST", f"/encounters/{e}/questions/{q}/speech", {"language": "te-IN"})["audio"]
    assert spoken(heard)[-1]["speaker"] == voices.ANY_LANGUAGE


def test_the_voice_can_be_heard_without_a_patient(doc, heard):  # noqa: F811
    api._sample.cache_clear()
    assert doc("POST", "/voices/sample", {"language": "te-IN"})["audio"]
    n = len(heard.sent)
    doc("POST", "/voices/sample", {"language": "te-IN"})
    assert len(heard.sent) == n  # hearing it again is free
    doc("POST", "/voices/sample", {"language": "ur-IN"}, status=422)


def test_without_a_speech_service_the_app_says_so(doc):
    api._sample.cache_clear()
    assert doc("GET", "/auth/me")["speech_off"]
    doc("POST", "/voices/sample", {"language": "en-IN"}, status=502)


def test_answers_typed_in_another_language_are_kept_in_english(doc, visit, heard, monkeypatch):  # noqa: F811
    works, down = httpx.post, []

    def post(url, **kw):
        if url.endswith("/translate") and kw["json"]["target_language_code"] == "en-IN":
            if down:
                return httpx.Response(500)
            if kw["json"]["input"] == "Since Monday":
                return httpx.Response(400, json={"error": {"message": "same language"}})
            return httpx.Response(200, json={"translated_text": "Chest pain with sweating since yesterday"})
        return works(url, **kw)
    monkeypatch.setattr(httpx, "post", post)
    _, e = visit()
    ids = [doc("POST", f"/encounters/{e}/questions", {"text": f"Question {i}?"})["questions"][-1]["id"] for i in range(4)]
    doc("POST", f"/encounters/{e}/question-mode", {"on": True})

    def answer(i, text, **kw):
        ws = doc("PATCH", f"/encounters/{e}/questions/{ids[i]}", {"answer_status": "answered", "answer": text, "answered_by": "patient"} | kw)
        q = next(q for q in ws["questions"] if q["id"] == ids[i])
        return q["answer"], q["answer_original"], ws
    a, original, ws = answer(0, "कल से सीने में तेज दर्द है")
    assert (a, original) == ("Chest pain with sweating since yesterday", "कल से सीने में तेज दर्द है")
    assert any("chest" in x["title"].lower() or "chest" in x["trigger"].lower() for x in ws["alerts"])  # the safety rules can read it now
    assert answer(1, "kal se dard hai", typed_in="hi-IN")[:2] == ("Chest pain with sweating since yesterday", "kal se dard hai")
    assert answer(2, "Since Monday", typed_in="hi-IN")[:2] == ("Since Monday", None)
    down.append(1)
    assert answer(3, "कल से")[:2] == ("कल से", None)  # nothing is lost when the service is down


def test_a_summary_in_another_language_is_turned_into_english(doc, visit, heard, monkeypatch):  # noqa: F811
    works = httpx.post
    monkeypatch.setattr(httpx, "post", lambda url, **kw: httpx.Response(200, json={"translated_text": "Fever"})
                        if url.endswith("/translate") else works(url, **kw))
    _, e = visit()
    record(doc, e, sound())
    heard.ai = {"summary": "बुखार", "symptoms": ["बुखार"], "denied": [], "background": [], "advice": ["Rest"], "unclear": []}
    s = doc("POST", f"/encounters/{e}/listening/summary")["summary"]["content"]
    assert (s["summary"], s["symptoms"], s["advice"]) == ("Fever", "- Fever", "- Rest")
