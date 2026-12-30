"""Recording, live suggestions, questions asked by the software, and summaries. Speech and AI services are simulated."""
import base64
import io
import json
import math
import wave
from array import array

import httpx
import pytest

from app import speech
from app.config import get_settings
from app.models import RecordingPart


def sound(seconds=1.0, level=8000, rate=16000, tone=440):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(array("h", (int(level * math.sin(i * tone * 6.28 / rate)) for i in range(int(rate * seconds)))).tobytes())
    return out.getvalue()


def files():
    return [p for p in get_settings().storage_dir.rglob("*") if p.is_file()]


@pytest.fixture
def heard(monkeypatch):
    """Sarvam switched on. `heard.say` is what the microphone picks up; `heard.ai` is the model's answer."""
    class Service:
        say, ai, status, sent = "Fever for three days", {}, 200, []
    svc = Service()
    svc.sent = []
    monkeypatch.setattr(get_settings(), "ai_provider", "sarvam")
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "k")

    def post(url, **kw):
        svc.sent.append((url.removeprefix("https://api.sarvam.ai"), kw))
        assert kw["headers"]["api-subscription-key"] == "k"
        if url.endswith("/speech-to-text"):
            body = {"transcript": svc.say, "language_code": "hi-IN"}
        elif url.endswith("/translate"):
            body = {"translated_text": "क्या आपको ठंड लगती है?"}
        elif url.endswith("/text-to-speech"):
            body = {"audios": [base64.b64encode(b"RIFFvoice").decode()]}
        else:
            body = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(svc.ai)}}]}
        return httpx.Response(svc.status, json=body)
    monkeypatch.setattr(httpx, "post", post)
    return svc


def record(api, e, *pieces, stop=True):
    r = api("POST", f"/encounters/{e}/recordings", {"consent": True, "language": "unknown"})["recording_id"]
    for i, p in enumerate(pieces, 1):
        out = api("POST", f"/recordings/{r}/parts?seq={i}", files={"file": ("a.wav", p)})
    if stop:
        out = api("POST", f"/recordings/{r}/stop")
    return r, out


def test_recording_is_saved_encrypted_and_can_be_played_back(doc, visit, heard, people):
    _, e = visit()
    a, b = sound(), sound(2, tone=300)
    r, out = record(doc, e, a, b, sound(1, level=20))
    rec = out["recordings"][0]
    assert rec["status"] == "stopped" and rec["seconds"] == 4 and [p["status"] for p in rec["parts"]] == ["done", "done", "silent"]
    assert rec["parts"][0]["text"] == "Fever for three days" and rec["parts"][0]["language"] == "hi-IN"
    path, sent = heard.sent[0]
    assert path == "/speech-to-text" and sent["data"] == {"model": "saaras:v4", "mode": "translate", "language_code": "unknown", "keyterms": '["Drishti"]'} and len(heard.sent) == 2
    assert not any(b"RIFF" in f.read_bytes()[:8] for f in files())
    got = doc("GET", f"/recordings/{r}/audio").content
    with wave.open(io.BytesIO(got)) as w:
        assert w.getnframes() == 4 * 16000 and w.readframes(16000) == a[44:]


def test_recording_needs_agreement_and_real_audio(doc, visit, heard):
    _, e = visit()
    doc("POST", f"/encounters/{e}/recordings", {"consent": False}, status=422)
    doc("POST", f"/encounters/{e}/recordings", {}, status=422)
    r, _ = record(doc, e, sound())
    for bad in (b"not audio", sound(rate=8000), sound(31), sound(0)):
        doc("POST", f"/recordings/{r}/parts?seq=5", files={"file": ("a.wav", bad)}, status=415)


def test_the_same_piece_sent_twice_is_kept_once(doc, visit, heard):
    _, e = visit()
    r, _ = record(doc, e, sound())
    out = doc("POST", f"/recordings/{r}/parts?seq=1", files={"file": ("a.wav", sound())})
    assert len(out["recordings"][0]["parts"]) == 1 and len(heard.sent) == 1
    doc("POST", f"/recordings/{r}/parts?seq=1", files={"file": ("a.wav", sound(2))}, status=409)


def test_nothing_is_lost_when_the_speech_service_fails(doc, visit, heard):
    _, e = visit()
    heard.status = 402
    r, out = record(doc, e, sound())
    assert out["recordings"][0]["parts"][0] | {"status": "failed"} == out["recordings"][0]["parts"][0]
    assert "credit is used up" in out["recordings"][0]["parts"][0]["error"]
    heard.status = 200
    out = doc("POST", f"/recordings/{r}/transcribe")
    assert out["recordings"][0]["parts"][0]["text"] == "Fever for three days"


def test_without_a_key_audio_stays_here_and_lines_can_be_typed(doc, visit, monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("nothing may be sent"))
    _, e = visit(complaint="Fever")
    r, out = record(doc, e, sound(), stop=False)
    assert "SARVAM_API_KEY" in out["speech_off"] and out["recordings"][0]["parts"][0]["status"] == "waiting"
    doc("POST", f"/recordings/{r}/transcribe", status=409)
    doc("POST", f"/recordings/{r}/lines", {"text": "Any chest pain? No. I have fever with chills and neck stiffness since Monday."})
    s = doc("POST", f"/encounters/{e}/listening/suggest")["suggestions"]
    assert [w["text"] for w in s["warning_signs"]] == ["Fever with neck stiffness"] and s["questions"] and s["provider"] == "builtin"
    assert not any("chest" in c["text"].lower() for c in s["considerations"])
    doc("POST", f"/recordings/{r}/stop")
    out = doc("POST", f"/encounters/{e}/listening/summary")["summary"]
    assert out["status"] == "draft" and "Neck stiffness" in out["content"]["symptoms"] and "chest pain" not in out["content"]["symptoms"]


def test_suggestions_hide_identity_and_the_doctor_decides_what_is_asked(doc, visit, heard):
    _, e = visit(name="Zubeida Verylongname")
    heard.say = "Zubeida says she has had a stiff neck and fever. Call 98765 43210"
    record(doc, e, sound(), stop=False)
    heard.ai = {"warning_signs": [], "questions": [{"text": "Any rash?", "reason": "Fever"}, {"text": "Any travel?", "reason": "Exposure"}],
                "considerations": [{"text": "Check for meningism", "reason": "Neck stiffness was said"}], "measurements": []}
    s = doc("POST", f"/encounters/{e}/listening/suggest")["suggestions"]
    assert s["warning_signs"][0]["text"] == "Fever with neck stiffness" and len(s["questions"]) == 2
    asked = json.dumps(heard.sent[-1][1]["json"])
    assert "stiff neck" in asked and "Zubeida" not in asked and "98765" not in asked
    assert doc("GET", f"/encounters/{e}")["questions"] == []  # nothing is asked until the doctor allows it
    w = doc("POST", f"/encounters/{e}/listening/ask", {"interaction_id": s["id"], "indexes": [1], "ask_patient": True})
    assert [(q["text"], q["status"]) for q in w["questions"]] == [("Any travel?", "authorized")] and w["encounter"]["question_mode"]
    doc("POST", f"/encounters/{e}/listening/ask", {"interaction_id": s["id"], "indexes": [1], "ask_patient": True})
    assert len(doc("GET", f"/encounters/{e}")["questions"]) == 1
    doc("POST", f"/encounters/{e}/listening/ask", {"interaction_id": s["id"], "indexes": [7]}, status=404)
    q = w["questions"][0]["id"]
    said = doc("POST", f"/encounters/{e}/questions/{q}/speech", {"language": "hi-IN"})
    assert said["text"].startswith("क्या") and base64.b64decode(said["audio"]) == b"RIFFvoice"
    assert heard.sent[-1][1]["json"]["language_code"] == "hi-IN"
    doc("POST", f"/encounters/{e}/questions/{q}/speech", {"language": "ur-IN"}, status=422)
    before = len(heard.sent)
    again = [doc("POST", f"/encounters/{e}/phrases/speech", {"key": "silent", "language": "hi-IN"}) for _ in range(2)]
    assert again[0] == again[1] and again[0]["audio"] and len(heard.sent) == before + 2  # translated and spoken once
    doc("POST", f"/encounters/{e}/phrases/speech", {"key": "anything", "language": "hi-IN"}, status=422)


CONVERSATION = {"summary": "Three days of fever.", "symptoms": ["Fever, 3 days"], "denied": ["Chest pain"], "background": [], "advice": ["Drink fluids"], "unclear": []}


def test_conversation_summary_is_reviewed_and_kept_with_the_visit(doc, visit, heard):
    _, e = visit()
    _, out = record(doc, e, sound(), stop=False)
    doc("POST", f"/encounters/{e}/listening/summary", status=409)
    assert any("Stop the recording" in b for b in doc("GET", f"/encounters/{e}")["blockers"])
    doc("POST", f"/recordings/{out['recordings'][0]['id']}/stop")
    heard.ai = CONVERSATION
    s = doc("POST", f"/encounters/{e}/listening/summary")["summary"]
    assert s["content"]["symptoms"] == "- Fever, 3 days" and s["status"] == "draft" and not s["outdated"]
    out = doc("PUT", f"/encounters/{e}/listening/summary", {"content": s["content"] | {"advice": "Rest"}, "approve": True})["summary"]
    assert out["status"] == "approved" and out["edited"] and out["content"]["advice"] == "Rest" and out["reviewed_by_name"] == "Doctor A"
    doc("PUT", f"/encounters/{e}/listening/summary", {"content": {"summary": "x"}}, status=409)
    record(doc, e, sound(2))
    assert doc("GET", f"/encounters/{e}/listening")["summary"]["outdated"]
    heard.status = 500
    doc("POST", f"/encounters/{e}/listening/summary", status=502)
    assert doc("GET", f"/encounters/{e}/listening")["summary"]["status"] == "approved"


HISTORY = {"overview": "45 year old with fever.", "problems": [], "medicines_and_allergies": [], "visits": [], "results": [], "to_check": []}


def test_whole_history_summary_is_stored_and_refreshed_only_when_the_record_changes(doc, visit, heard):
    pid, e = visit(name="Zubeida Verylongname", complaint="Cough for Zubeida")
    assert doc("GET", f"/patients/{pid}/summary") == {"summary": None}
    heard.ai = HISTORY
    first = doc("POST", f"/patients/{pid}/summary", {})["summary"]
    sent = json.dumps(heard.sent[-1][1]["json"])
    assert "unfinished, not confirmed" in sent and "Zubeida" not in sent and "GP-0" not in sent
    assert doc("POST", f"/patients/{pid}/summary", {})["summary"]["id"] == first["id"] and len(heard.sent) == 1
    assert doc("POST", f"/patients/{pid}/summary/{first['id']}/review")["summary"]["reviewed_by_name"] == "Doctor A"
    doc("PUT", f"/patients/{pid}", {"name": "Zubeida Verylongname", "age_years": 45, "sex": "male", "family_history": "Father had diabetes"})
    assert doc("GET", f"/patients/{pid}/summary")["summary"]["outdated"]
    again = doc("POST", f"/patients/{pid}/summary", {})["summary"]
    assert again["id"] != first["id"] and not again["outdated"] and "diabetes" in json.dumps(heard.sent[-1][1]["json"])


def test_history_summary_works_in_demonstration_mode(doc, visit):
    pid, _ = visit()
    s = doc("POST", f"/patients/{pid}/summary", {})["summary"]
    assert s["provider"] == "builtin" and s["content"]["overview"].startswith("45-year-old male with 1 recorded visit.")
    empty = doc("POST", "/patients", {"name": "No Visits", "age_years": 20, "sex": "female"})["id"]
    doc("POST", f"/patients/{empty}/summary", {}, status=422)


def test_deleting_a_recording_removes_audio_text_and_summary(doc, visit, heard):
    _, e = visit()
    before = len(files())
    r, _ = record(doc, e, sound())
    heard.ai = CONVERSATION
    doc("POST", f"/encounters/{e}/listening/summary")
    assert len(files()) == before + 1
    out = doc("POST", f"/recordings/{r}/delete", {"reason": "Patient changed their mind"})
    assert len(files()) == before and out["summary"] is None and out["recordings"][0]["parts"] == [] and out["recordings"][0]["status"] == "deleted"
    doc("GET", f"/recordings/{r}/audio", status=404)
    doc("POST", f"/recordings/{r}/parts?seq=2", files={"file": ("a.wav", sound())}, status=409)


def test_other_clinics_and_non_doctors_get_nothing(doc, other, boss, visit, heard, db_a):
    pid, e = visit()
    r, _ = record(doc, e, sound())
    for api, status in ((other, 404), (boss, 403)):
        api("GET", f"/encounters/{e}/listening", status=status)
        api("GET", f"/recordings/{r}/audio", status=status)
        api("POST", f"/recordings/{r}/parts?seq=2", files={"file": ("a.wav", sound())}, status=status)
        api("POST", f"/recordings/{r}/delete", {"reason": "not allowed"}, status=status)
        api("POST", f"/patients/{pid}/summary", {}, status=status)
    part = db_a.query(RecordingPart).filter_by(recording_id=r).one()
    raw = db_a.connection().exec_driver_sql(f"select text from recording_parts where id='{part.id}'").scalar()
    assert "Fever" not in raw and part.text == "Fever for three days"


def test_a_new_recording_closes_one_left_open(doc, visit, heard):
    _, e = visit()
    record(doc, e, sound(), stop=False)
    _, out = record(doc, e, sound(), stop=False)
    assert [r["status"] for r in out["recordings"]] == ["stopped", "recording"]


def test_speech_errors_are_safe_to_show(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_provider", "sarvam")
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "k")

    def down(*a, **k):
        raise httpx.ConnectError("secret detail")
    monkeypatch.setattr(httpx, "post", down)
    with pytest.raises(speech.SpeechError, match="could not be reached"):
        speech.transcribe(sound())


def test_everyone_is_told_when_the_credit_is_used_up_and_when_it_is_back(doc, other, visit, heard):
    flag = lambda api: api.http.get("/api/auth/me").headers.get("x-ai-credit")  # noqa: E731
    _, e = visit()
    assert flag(doc) is None
    heard.status = 402
    r, out = record(doc, e, sound())
    assert flag(doc) == "all" and flag(other) == "all" and out["recordings"][0]["seconds"] == 1
    w = doc("POST", f"/encounters/{e}/questions/suggest")
    assert "credit is used up" in w["ai"]["history"]["error"]
    heard.status = 200
    out = doc("POST", f"/recordings/{r}/transcribe")  # credit was added
    assert out["recordings"][0]["parts"][0]["status"] == "done" and flag(doc) is None


@pytest.mark.parametrize("status,code,out", [(402, "insufficient_quota_error", True), (429, "seat_budget_exhausted_error", True),
                                             (429, "rate_limit_exceeded_error", False), (500, "internal_server_error", False)])
def test_only_an_empty_balance_counts_as_no_credit(monkeypatch, status, code, out):
    from app import credit
    monkeypatch.setattr(get_settings(), "ai_provider", "anthropic")  # Claude for text, Sarvam for speech
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "k")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(status, json={"error": {"code": code, "message": "x"}}))
    with pytest.raises(speech.SpeechError):
        speech.transcribe(sound())
    assert credit.unavailable() == ("speech" if out else "")


def test_claude_spend_limit_counts_as_no_credit(doc, visit, monkeypatch):
    import anthropic
    import httpx2
    from app import credit
    monkeypatch.setattr(get_settings(), "ai_provider", "anthropic")
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "k")
    body = {"type": "error", "error": {"type": "billing_error", "message": "x"}}
    real = anthropic.Anthropic
    monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: real(**kw, http_client=httpx2.Client(
        transport=httpx2.MockTransport(lambda request: httpx2.Response(402, json=body)))))
    _, e = visit()
    assert "credit is used up" in doc("POST", f"/encounters/{e}/questions/suggest")["ai"]["history"]["error"]
    assert credit.unavailable() == "text"
