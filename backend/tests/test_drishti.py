"""Drishti, the doctor's voice assistant."""
import smtplib
from datetime import date, timedelta

import httpx
import pytest

from app import assistant, messaging
from app.config import get_settings
from .test_consultation import _finish
from .test_listening import heard, record, sound  # noqa: F401


@pytest.mark.parametrize("said,name,arg", [
    ("Drishti, open medicines.", "open", "medicines"), ("Drishti, go to the examination page.", "open", "exam"), ("Hey Dristi show me the reports", "open", "tests"),
    ("Drishti. Next step.", "next", ""), ("Drishti, go back.", "back", ""), ("Vision, open the plan.", "open", "plan"), ("Trishti, show suggestions.", "show_suggestions", ""),
    ("Drishti, what should I ask?", "suggest_questions", ""), ("Drishti, ask the patient questions.", "ask_patient", ""), ("Drishti, stop asking.", "stop_asking", ""),
    ("Drishti, please stop the recording.", "stop_recording", ""), ("Drishti, start recording again.", "start_recording", ""), ("Drishti, summarize the conversation.", "summarise", ""),
    ("Drishti, show the patient summary.", "patient_summary", ""), ("Drishti, review this case.", "review_case", ""), ("Drishti, check the medicines.", "check_medicines", ""),
    ("Drishti, save the values.", "save_values", ""), ("Drishti, add all medicines.", "save_medicines", ""), ("Drishti, follow up after one week.", "follow_up", "7"),
    ("Drishti, follow up in 10 days.", "follow_up", "10"), ("Drishti, prepare the note.", "prepare_note", ""), ("Drishti, finish the consultation.", "finish", ""),
    ("Drishti, yes.", "yes", ""), ("Drishti, cancel.", "no", ""), ("Drishti, help.", "help", ""), ("Drishti, turn off.", "off", ""), ("Drishti!", "wake", ""),
    ("Drishti, open your mouth.", "unknown", ""), ("दृष्टि, open history.", "open", "history")])
def test_commands(said, name, arg):
    rest, (c,) = assistant.take(said)
    assert (c.name, c.arg) == (name, arg)
    assert rest == (said.split(", ", 1)[1] if name == "unknown" else "")  # nothing said is lost when it was not a command


@pytest.mark.parametrize("said,field,text", [
    ("Drishti, add to the plan: drink plenty of fluids. Rest for two days.", "plan", "Drink plenty of fluids. Rest for two days."),
    ("Drishti, diagnosis is viral fever.", "assessment", "Viral fever"), ("Drishti, write in examination chest is clear.", "examination", "Chest is clear."),
    ("Drishti, add steam inhalation to the plan.", "plan", "Steam inhalation"), ("Drishti, note that the pain is worse at night.", "", "The pain is worse at night."),
    ("Drishti, the chief complaint is fever and cough.", "complaint", "Fever and cough"), ("Drishti, add tests CBC and chest X-ray.", "investigations_ordered", "CBC and chest X-ray.")])
def test_dictation(said, field, text):
    rest, (c,) = assistant.take(said)
    assert (rest, c.name, c.arg, c.text) == ("", "write", field, text)


@pytest.mark.parametrize("said", [
    "I have had fever for three days. Open the medicines box.", "My vision is blurred. Next to it I see spots.", "Vision, it is blurred since Monday.", "Stop the recording please.",
    "My daughter Drishti has a cough.", "Drishti is my sister's name.", "Yes. Save it.", "Sight is weak in the left eye."])
def test_ordinary_talk_is_not_a_command(said):
    assert assistant.take(said) == (said, [])


def test_talk_around_a_command_stays_in_the_conversation():
    rest, cs = assistant.take("The cough is dry. Drishti, open medicines. I also feel weak.")
    assert rest == "The cough is dry. I also feel weak." and [c.name for c in cs] == ["open"]
    rest, cs = assistant.take("Drishti, prescribe paracetamol 500 mg twice a day for three days.")
    assert rest == "prescribe paracetamol 500 mg twice a day for three days." and cs[0].name == "prescribe"
    rest, cs = assistant.take("Drishti, temperature is 101.")
    assert rest == "temperature is 101." and cs[0].name == "values"
    assert assistant.take("Drishti, open plan. Drishti, next.")[1][1].name == "next"


def test_the_name_alone_waits_for_the_command():
    assert assistant.take("Open medicines. It hurts here.", awake=True) == ("It hurts here.", [assistant.Command("open", "medicines", "", "Open medicines.")])
    assert assistant.take("Yes.", awake=True) == ("Yes.", [])
    assert [c.name for c in assistant.take("Drishti. Drishti, open medicines.")[1]] == ["open"]
    assert [c.name for c in assistant.take("Drishti, next. Drishti")[1]] == ["next", "wake"]
    assert assistant.take("It hurts here.", awake=True) == ("It hurts here.", [])


def test_while_the_patient_is_asked_only_stop_counts():
    said = "Drishti, add to the plan nothing. Drishti, finish the consultation."
    assert assistant.take(said, asking=True) == (said, [])
    assert [c.name for c in assistant.take("Drishti, stop.  Drishti, stop asking.", asking=True)[1]] == ["stop_asking"]
    assert assistant.take("Stop asking.", asking=True) == ("Stop asking.", [])


def test_a_patient_called_drishti():
    assert assistant.take("Drishti, how are you feeling?", sure=False) == ("Drishti, how are you feeling?", [])
    assert assistant.take("Drishti, open medicines.", sure=False)[1][0].name == "open"
    assert assistant.named("Drishti Rao") and not assistant.named("Asha Rao")


@pytest.mark.parametrize("said,name", [
    ("Drishti, show medical history.", "patient_summary"), ("Drishti, show me the patient's full medical history.", "patient_summary"),
    ("Drishti, present your analysis on the history.", "review_case"), ("Drishti, give me your analysis.", "review_case"),
    ("Drishti, analyse the uploaded reports.", "analyse_reports"), ("Drishti, analyze reports uploaded.", "analyse_reports"),
    ("Drishti, mute.", "mute"), ("Drishti, turn off your voice.", "mute"), ("Drishti, unmute.", "unmute"), ("Drishti, show history.", "patient_summary"),
    ("Drishti, stop listening.", "stop_recording"), ("Drishti, show reports.", "open")])
def test_more_commands(said, name):
    assert [c.name for c in assistant.take(said)[1]] == [name]


def piece(doc, e, seq=1, r=None, **q):
    r = r or doc("POST", f"/encounters/{e}/recordings", {"consent": True})["recording_id"]
    return r, doc("POST", f"/recordings/{r}/parts?seq={seq}&drishti=1" + "".join(f"&{k}={v}" for k, v in q.items()), files={"file": ("a.wav", sound(1 + seq / 10))})


def test_a_command_is_not_part_of_the_conversation(doc, visit, heard):  # noqa: F811
    _, e = visit()
    heard.say = "The cough is dry. Drishti, add to the plan: steam inhalation."
    r, out = piece(doc, e)
    assert out["drishti"] == [{"name": "write", "arg": "plan", "text": "Steam inhalation.", "said": "add to the plan: steam inhalation."}]
    p = out["recordings"][0]["parts"][0]
    assert (p["text"], p["command"]) == ("The cough is dry.", "add to the plan: steam inhalation.")
    assert doc("GET", f"/encounters/{e}")["encounter"]["plan"] == ""  # the doctor has not confirmed anything
    assert '"keyterms"' not in str(heard.sent[0]) and heard.sent[0][1]["data"]["keyterms"] == '["Drishti"]'
    heard.say = "Drishti."
    assert piece(doc, e, 2, r)[1]["drishti"][0]["name"] == "wake"
    heard.say = "Open medicines."
    out = piece(doc, e, 3, r, awake=1)[1]
    assert out["drishti"][0]["arg"] == "medicines" and out["recordings"][0]["parts"][2]["status"] == "silent"
    heard.ai = {"summary": "s", "symptoms": [], "denied": [], "background": [], "advice": [], "unclear": []}
    doc("POST", f"/recordings/{r}/stop")
    doc("POST", f"/encounters/{e}/listening/summary")
    assert "steam" not in str(heard.sent[-1]).lower()


@pytest.mark.parametrize("without_hint,commands", [("", []), ("Hmm.", []), ("Trishti.", ["wake"])])
def test_noise_taken_for_the_name_calls_nobody(doc, visit, heard, monkeypatch, without_hint, commands):  # noqa: F811
    _, e = visit()
    first = httpx.post
    monkeypatch.setattr(httpx, "post", lambda url, **kw: httpx.Response(200, json={"transcript": without_hint, "language_code": "en-IN"})
                        if url.endswith("/speech-to-text") and "keyterms" not in kw["data"] else first(url, **kw))
    heard.say = "Drishti. Drishti."
    _, out = piece(doc, e)
    assert [c["name"] for c in out["drishti"]] == commands and not out["recordings"][0]["parts"][0]["text"]


def test_words_the_rules_do_not_know_go_to_the_ai(doc, visit, heard):  # noqa: F811
    _, e = visit()
    heard.say, heard.ai = "It is dry. Drishti, take me where I can see the blood results.", {"command": "open:tests"}
    r, out = piece(doc, e)
    assert out["drishti"][0]["arg"] == "tests" and out["recordings"][0]["parts"][0]["text"] == "It is dry."
    heard.say, heard.ai = "Drishti, how is the weather?", {"command": "none"}
    out = piece(doc, e, 2, r)[1]
    assert out["drishti"][0]["name"] == "unknown" and out["recordings"][0]["parts"][1]["text"] == "how is the weather?"


def test_answers_of_the_patient_cannot_command(doc, visit, heard):  # noqa: F811
    _, e = visit()
    doc("POST", f"/encounters/{e}/question-mode", {"on": True})
    heard.say = "Drishti, finish the consultation."
    r, out = piece(doc, e)
    assert out["drishti"] == [] and out["recordings"][0]["parts"][0]["text"] == heard.say
    heard.say = "Drishti, stop asking."
    assert piece(doc, e, 2, r)[1]["drishti"][0]["name"] == "stop_asking"


def test_without_a_recording_only_commands_are_heard(doc, visit, heard):  # noqa: F811
    _, e = visit()
    doc("POST", f"/encounters/{e}/drishti/start", {"consent": False}, status=422)
    doc("POST", f"/encounters/{e}/drishti/start", {"consent": True})
    hear = lambda: doc("POST", f"/encounters/{e}/drishti/hear", files={"file": ("a.wav", sound())})["drishti"]  # noqa: E731
    heard.say = "I have a pain in my chest."
    assert hear() == []
    heard.say = "Drishti, oxygen is 97."
    assert hear()[0]["name"] == "values"
    said = "Drishti, prescribe paracetamol 500 mg twice a day."
    heard.say = said
    heard.ai = {"medicines": [{"drug": "Paracetamol", "strength": "500 mg", "dose": "", "route": "", "frequency": "Twice daily", "duration": "", "instructions": "",
                               "quotes": ["prescribe paracetamol 500 mg twice a day"], "name_is_clear": True, "withdrawn": False}]}
    hear()
    ws = doc("GET", f"/encounters/{e}")
    assert ws["heard_waiting"]["spo2"]["value"] == 97 and ws["heard_medicines"][0]["drug"] == "Paracetamol" and ws["vitals"] == {} and ws["orders"] == []
    assert doc("GET", f"/encounters/{e}/listening")["recordings"] == []


def test_a_slow_answer_of_the_speech_service_is_tried_again(doc, visit, heard, monkeypatch):  # noqa: F811
    import httpx
    works, n = httpx.post, []
    monkeypatch.setattr(httpx, "post", lambda url, **kw: httpx.Response(408) if url.endswith("speech-to-text") and not n.append(1) and len(n) < 2 else works(url, **kw))
    _, e = visit()
    assert piece(doc, e)[1]["recordings"][0]["parts"][0]["status"] == "done"


def test_a_full_disk_is_named(doc, visit, heard, monkeypatch):  # noqa: F811
    from app.clinical import conversation
    _, e = visit()
    r = doc("POST", f"/encounters/{e}/recordings", {"consent": True})["recording_id"]

    def full(*_):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(conversation, "store_audio", full)
    assert "disk may be full" in doc("POST", f"/recordings/{r}/parts?seq=1", files={"file": ("a.wav", sound())}, status=507)["detail"]


def test_it_can_be_switched_off(doc, visit, heard, monkeypatch):  # noqa: F811
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "features_off", "drishti")
    _, e = visit()
    heard.say = "Drishti, open medicines."
    out = piece(doc, e)[1]
    assert out["drishti"] == [] and out["recordings"][0]["parts"][0]["text"] == heard.say
    doc("POST", f"/encounters/{e}/drishti/start", {"consent": True}, status=409)


def test_the_replies_are_spoken_once(doc, heard):  # noqa: F811
    assert doc("POST", "/drishti/say", {"text": "I am listening for you, doctor."})["audio"]
    n = len(heard.sent)
    doc("POST", "/drishti/say", {"text": "I am listening for you, doctor."})
    assert len(heard.sent) == n


@pytest.mark.parametrize("said,name,arg", [
    ("Schedule the next appointment in two weeks", "follow_up", "14"), ("Book an appointment on 15 January.", "follow_up", "16"), ("Schedule an appointment next Monday.", "follow_up", "5"),
    ("Follow up tomorrow.", "follow_up", "1"), ("In two weeks.", "follow_up", "14"), ("Set up the follow-up.", "follow_up", ""), ("Follow up on 31 February.", "unknown", ""),
    ("Set up WhatsApp.", "reminder", "whatsapp"), ("Email.", "reminder", "email"), ("Set up a reminder by email.", "reminder", "email"), ("Remind the patient.", "reminder", ""),
    ("Cancel the reminder.", "reminder", "none"), ("What did I forget?", "whats_left", ""), ("Return to draft.", "reopen", ""), ("Print it.", "print", ""), ("Upload a report.", "add_report", ""), ("Close this.", "close", ""), ("Close the history.", "close", ""), ("Close the consultation.", "finish", ""),
    ("Show up history.", "patient_summary", ""), ("Show the history.", "patient_summary", ""), ("Open history.", "open", "history"),
    ("Take a photo of the report.", "photo", ""), ("Take the photo.", "photo", ""), ("Scan the report.", "photo", ""), ("Use my phone.", "phone_camera", ""), ("Use my phone as the camera.", "phone_camera", "")])
def test_appointments_and_reminders(said, name, arg):
    _, (c,) = assistant.take("Drishti, " + said, today=date(2026, 12, 30))
    assert (c.name, c.arg) == (name, arg)


@pytest.fixture
def mail(monkeypatch):
    """A mail server that keeps what it is given."""
    sent = []

    class Server:
        refuse = False
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self): pass
        def login(self, user, password):
            if Server.refuse: raise smtplib.SMTPAuthenticationError(535, b"no")
        def send_message(self, msg): sent.append(msg)
    cfg = get_settings()
    for k, v in {"messaging_mode": "live", "smtp_host": "mail.example", "smtp_from": "clinic@example.com", "smtp_username": "u", "smtp_password": "p"}.items():
        monkeypatch.setattr(cfg, k, v)
    monkeypatch.setattr(messaging.smtplib, "SMTP", Server)
    messaging._works.clear()
    return Server, sent


def test_reminder_asked_for_during_the_consultation(doc, visit, mail):
    day = (date.today() + timedelta(days=9)).isoformat()
    _, e = visit()
    url = f"/encounters/{e}/reminder-plan"
    doc("PUT", url, {"channel": "email"}, status=422)  # no date yet
    w = doc("GET", f"/encounters/{e}")
    w = doc("PATCH", f"/encounters/{e}", {"revision": w["encounter"]["revision"], "follow_up_date": day})
    assert w["reminder_options"][0] == {"channel": "email", "to": "", "allowed": False, "preferred": False, "problem": ""}
    assert "not connected" in doc("PUT", url, {"channel": "whatsapp", "agreed": True}, status=409)["detail"]
    doc("PUT", url, {"channel": "email"}, status=409)  # the patient has not agreed
    doc("PUT", url, {"channel": "email", "agreed": True}, status=422)  # no address
    w = doc("PUT", url, {"channel": "email", "agreed": True, "email": "asha.rao@example.com"})
    assert w["encounter"]["reminder_channel"] == "email" and w["reminder_options"][0]["to"] == "as•••@example.com" and w["messages"] == []
    w = _finish(doc, e)
    assert [(m["channel"], m["status"]) for m in w["messages"]] == [("email", "scheduled")]
    doc("POST", f"/encounters/{e}/amend", {"reason": "Spelling"})
    assert [m["status"] for m in _finish(doc, e)["messages"]] == ["cancelled", "scheduled"]


def test_reminder_problems_are_told_with_what_helps(doc, visit, mail, monkeypatch):
    server, _ = mail
    _, e = visit(email="a@example.com", contact_permissions={"email": True})
    w = doc("GET", f"/encounters/{e}")
    doc("PATCH", f"/encounters/{e}", {"revision": w["encounter"]["revision"], "follow_up_date": (date.today() + timedelta(days=9)).isoformat()})
    server.refuse = True
    assert "SMTP_PASSWORD" in doc("PUT", f"/encounters/{e}/reminder-plan", {"channel": "email"}, status=409)["detail"]
    monkeypatch.setattr(get_settings(), "messaging_mode", "simulate")
    assert "not switched on" in doc("PUT", f"/encounters/{e}/reminder-plan", {"channel": "email"}, status=409)["detail"]
    server.refuse = False
    monkeypatch.setattr(get_settings(), "messaging_mode", "live")
    doc("PUT", f"/encounters/{e}/reminder-plan", {"channel": "email"})
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    assert _finish(doc, e)["encounter"]["status"] == "finalized"  # a reminder never stops the consultation from being finished


def test_another_clinic_cannot_reach_drishti(doc, other, visit, heard):  # noqa: F811
    _, e = visit()
    other("POST", f"/encounters/{e}/drishti/start", {"consent": True}, status=404)
    other("PUT", f"/encounters/{e}/reminder-plan", {"channel": None}, status=404)
    other("GET", f"/encounters/{e}", status=404)
    r = other.http.post(f"/api/encounters/{e}/drishti/hear", files={"file": ("a.wav", sound(), "audio/wav")})
    assert r.status_code == 404 and not heard.sent  # nothing was sent anywhere


def test_what_leaves_the_app(doc, visit, heard):  # noqa: F811
    """Sound goes to speech recognition, and words the rules do not know go to the AI. The patient's name and contacts never do."""
    p, e = visit(name="Zubeida Quraishi", email="zubeida@example.com", phone="+91 98111 22334", contact_permissions={"email": True})
    heard.say, heard.ai = "Drishti, take me where Zubeida Quraishi can be reached.", {"command": "open:plan"}
    r = doc.http.post(f"/api/encounters/{e}/drishti/hear", files={"file": ("a.wav", sound(), "audio/wav")})
    assert r.json()["drishti"][0]["name"] == "open"
    sent = str(heard.sent[1:]).lower()  # the first is the sound itself
    assert "take me where" in sent
    assert not any(x in sent for x in ("zubeida", "quraishi", "98111", "example.com"))
    assert doc("GET", f"/encounters/{e}/listening")["recordings"] == []  # nothing said without a recording is kept
    heard.say, heard.ai = "Drishti, prescribe paracetamol 500 mg for Zubeida Quraishi, number 98111 22334.", {"medicines": []}
    before = len(heard.sent)
    doc.http.post(f"/api/encounters/{e}/drishti/hear", files={"file": ("a.wav", sound(), "audio/wav")})
    sent = str(heard.sent[before:]).lower()
    assert "paracetamol 500 mg" in sent and not any(x in sent for x in ("zubeida", "quraishi", "98111"))


@pytest.mark.parametrize("said,name,arg", [
    *[(s, "next", "") for s in ("Move to next page.", "Move to the next page.", "Go to next page.", "Next page.", "Take me to the next page please.", "Go forward.", "Change to the next tab.", "Go one page ahead.",
                                "Can you move to the next page?", "Please go to the next step.", "Switch to next section.", "Next.", "Move ahead.", "Proceed to the next page.")],
    *[(s, "back", "") for s in ("Move to previous page.", "Go to the previous page.", "Go one page back.", "Take me back.", "Move back.", "Go back to the previous page.", "Previous.", "Go back.")],
    *[(s, "open", a) for s, a in (("Move to medicines page.", "medicines"), ("Move to the reports page.", "tests"), ("Take me to the examination page.", "exam"), ("Medicines page.", "medicines"), ("Medicines.", "medicines"), ("Examination.", "exam"), ("Reports.", "tests"), ("Move to examination.", "exam"), ("Move to reports.", "tests"), ("Change to reports.", "tests"),
                                  ("Go to history page.", "history"), ("Show the history page.", "history"), ("Go back to history.", "history"), ("Switch to assessment.", "assessment"), ("Page 3.", "assessment"),
                                  ("Go to the fourth page.", "tests"), ("Go to step two.", "exam"), ("Last page.", "signoff"), ("Go to the last page.", "signoff"), ("Jump to sign off.", "signoff"), ("Move on to plan.", "plan"),
                                  ("I want to see the reports.", "tests"), ("Move to this page.", ""), ("Change the page.", ""))],
    ("Print this page.", "print", ""), ("Go to the next patient.", None, ""), ("Schedule the next appointment.", "follow_up", ""), ("Change the medicine.", None, ""), ("Continue asking.", "ask_patient", ""),
    ("Open your mouth.", None, ""), ("Show me your back.", None, "")])
def test_pages_in_the_words_doctors_use(said, name, arg):
    command = assistant.understand(said)[0]
    assert (command and command.name, command.arg if command else "") == (name, arg)


@pytest.mark.parametrize("said,left", [
    ("Drishti. I have fever since Monday.", "I have fever since Monday."), ("Drishti, open medicines. The cough is dry.", "The cough is dry."),
    ("Drishti, I have pain in my chest.", "I have pain in my chest."), ("Please Drishti open medicines. It hurts.", "It hurts."), ("Open medicines, Drishti. It hurts.", "It hurts."),
    ("The medical history is on your screen. I took paracetamol.", "I took paracetamol."), ("My daughter Drishti has fever too.", "My daughter Drishti has fever too."),
    ("Drishti is my daughter. She coughs.", "Drishti is my daughter. She coughs."), ("Drishti, prescribe paracetamol 500 mg twice daily.", "prescribe paracetamol 500 mg twice daily."),
    ("Yes doctor. No cough.", "Yes doctor. No cough."), ("Drishti.\nDrishti.\nFever.", "Fever.")])
def test_the_conversation_holds_nothing_of_the_assistant(said, left):
    assert assistant.conversation_only(said) == left


def test_old_conversations_are_cleaned_for_the_ai(doc, visit, heard):  # noqa: F811
    from app.db import SessionLocal
    from app.models import RecordingPart
    _, e = visit()
    heard.say = "Fever for three days."
    r, _ = piece(doc, e)
    with SessionLocal() as db:
        from app.db import set_clinic
        from app.models import Recording
        rec = db.get(Recording, r)
        if rec:
            set_clinic(db, rec.clinic_id)
        db.query(RecordingPart).filter_by(recording_id=r).update({"text": "Drishti. Fever for three days. Please Drishti open medicines."})
        db.commit()
    doc("POST", f"/recordings/{r}/stop")
    heard.ai = {"summary": "Fever for three days. Drishti was mentioned several times.", "symptoms": ["Fever"], "denied": [], "background": ["Daughter Drishti has asthma"], "advice": [],
                "unclear": ["The word Drishti was repeated"]}
    out = doc("POST", f"/encounters/{e}/listening/summary")["summary"]["content"]
    asked = str(heard.sent[-1][1]["json"]["messages"][1]).lower()
    assert "drishti" not in asked and "fever for three days" in asked
    assert out["summary"] == "Fever for three days." and out["unclear"] == "" and "asthma" in out["background"]
