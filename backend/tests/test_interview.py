"""GP-AI asks the patient until the topics the doctor allowed are complete."""
import json

import pytest

from app.clinical import interview
from app.config import get_settings
from app.models import AuditEvent
from sqlalchemy import select

from .test_listening import heard, record, sound  # noqa: F401

ALL = [t.key for t in interview.TOPICS]


def begin(doc, e, topics=ALL):
    return doc("POST", f"/encounters/{e}/interview", {"topics": topics})


def step(doc, e, status=None):
    return doc("POST", f"/encounters/{e}/interview/next", status=status)


def waiting(w):
    return [q for q in w["questions"] if q["status"] == "authorized" and q["answer_status"] == "unanswered"]


def answer(doc, e, q, status="answered", text="Something", http=None):
    return doc("PATCH", f"/encounters/{e}/questions/{q['id']}", {"answer_status": status, "answer": text if status == "answered" else "", "answered_by": "patient"}, status=http)


def states(w):
    return {t["key"]: t["state"] for t in w["interview"]["topics"]}


def says(known=(), ask=None, scope=ALL, **other):
    """The AI's answer: `known` is {topic: quote}, `ask` is (topic, text)."""
    known = dict(known)
    return {"topics": [{"topic": k, "state": "known" if k in known else other.get(k, "missing"), "quote": known.get(k, "")} for k in scope],
            "questions": [{"topic": ask[0], "text": ask[1], "reason": "Needed"}] if ask else []}


def test_one_permission_is_enough_and_asking_ends_by_itself(doc, visit):
    """Without an AI, prepared questions cover every topic."""
    _, e = visit("Fever and cough", days=5)
    w = begin(doc, e)
    assert w["interview"]["state"] == "asking" and w["encounter"]["question_mode"] and not w["questions"]
    count = 0
    while (w := step(doc, e))["interview"]["state"] == "asking":
        q, = waiting(w)  # one at a time, already allowed
        assert q["topic"] and q["origin"] == "ai"
        assert len(waiting(step(doc, e))) == 1  # asking twice does not add a second one
        w = answer(doc, e, q, "negative" if q["topic"] in ("warning", "allergies") else "answered")
        assert not next(x for x in w["questions"] if x["id"] == q["id"])["verified"]
        count += 1
        assert count < 30
    assert w["interview"]["state"] == "complete" and set(states(w).values()) == {"known"} and 10 < count <= interview.MOST
    assert "pregnancy" not in states(w)  # a man of 45
    texts = [q["text"] for q in w["questions"]]
    assert len(set(texts)) == len(texts)
    assert not {"main", "duration"} & {q["topic"] for q in w["questions"]}  # the doctor had already written these
    quotes = {t["key"]: t["quote"] for t in w["interview"]["topics"]}
    assert quotes["main"] == "Fever and cough" and quotes["duration"] == "5 days" and quotes["allergies"].startswith("No. ")


def test_the_ai_follows_the_answers_until_nothing_is_missing(doc, visit, heard, db_a):  # noqa: F811
    _, e = visit("Headache", name="Zubeida Verylongname")
    scope = ["main", "symptoms", "warning", "allergies"]
    begin(doc, e, scope)
    heard.ai = says(ask=("warning", "Did it start suddenly?"), scope=scope)
    q, = waiting(step(doc, e))
    assert q["text"] == "Did it start suddenly?" and q["interaction_id"]
    answer(doc, e, q, text="Yes, like a blow, Zubeida said")
    heard.ai = says({"symptoms": "throbbing on one side"}, ("warning", "Is your neck stiff?"), scope)
    w = step(doc, e)
    assert states(w)["symptoms"] == "missing"  # nobody said this, so it does not count
    sent = json.dumps(heard.sent[-1][1]["json"])
    assert "like a blow" in sent and "Zubeida" not in sent and "complete_when" in sent
    answer(doc, e, waiting(w)[0], "negative")
    heard.ai = says({"warning": "No. Is your neck stiff?"}, ("symptoms", "Does light hurt your eyes?"), scope)
    w = step(doc, e)
    assert states(w)["warning"] == "known"
    answer(doc, e, waiting(w)[0], "declined")
    heard.ai = says({"warning": "like a blow"}, ("allergies", "Has any medicine given you a rash?"), scope, symptoms="unavailable")
    w = step(doc, e)
    assert states(w)["symptoms"] == "unavailable"
    answer(doc, e, waiting(w)[0], text="Penicillin gave me a rash")
    heard.ai = says({"warning": "like a blow", "allergies": "penicillin gave me a rash"}, None, scope, symptoms="unavailable")
    w = step(doc, e)
    assert w["interview"]["state"] == "complete" and not waiting(w) and not w["interview"]["prepared"]
    assert len(w["questions"]) == 4
    before = len(heard.sent)
    assert step(doc, e)["interview"]["state"] == "complete" and len(heard.sent) == before
    events = [a.action for a in db_a.scalars(select(AuditEvent).where(AuditEvent.entity_id == e))]
    assert events.count("interview.question") == 4 and "interview.allow" in events and "interview.end" in events


def test_an_ai_that_repeats_itself_or_leaves_the_topics_cannot_go_on_for_ever(doc, visit, heard):  # noqa: F811
    _, e = visit()
    scope = ["course", "severity"]
    begin(doc, e, scope)
    heard.ai = says(ask=("exposure", "Do you smoke?"), scope=scope)  # a topic the doctor did not allow
    w = step(doc, e)
    assert waiting(w)[0]["topic"] == "course" and not waiting(w)[0]["interaction_id"]
    n = 0
    while w["interview"]["state"] == "asking":
        n += 1
        heard.ai = says(ask=("severity", f"How bad is it, asked {min(n, 9)} times?"), scope=scope)
        answer(doc, e, waiting(w)[0], text="Hard to say")
        w = step(doc, e)
        assert n < 12
    assert states(w) == {"course": "unclear", "severity": "unclear"} and n <= 6  # left to the doctor, not called known


def test_when_the_ai_fails_prepared_questions_go_on(doc, visit, heard):  # noqa: F811
    _, e = visit()
    begin(doc, e, ["course", "past", "medicines"])
    heard.status = 500
    w = step(doc, e)
    n = 0
    while w["interview"]["state"] == "asking":
        n += 1
        answer(doc, e, waiting(w)[0], "unknown" if waiting(w)[0]["topic"] == "medicines" else "answered")
        w = step(doc, e)
    assert w["interview"]["state"] == "complete" and w["interview"]["prepared"] and n == 4
    assert states(w) == {"course": "known", "past": "known", "medicines": "unavailable"}
    assert len([1 for path, _ in heard.sent if "chat" in path]) <= 4  # it stops trying after two failures


def test_the_doctor_can_stop_and_a_rejected_question_is_not_asked(doc, visit, other):
    _, e = visit()
    begin(doc, e, ["course", "past"])
    q = waiting(step(doc, e))[0]
    w = doc("POST", f"/encounters/{e}/question-mode", {"on": False})
    assert w["interview"]["state"] == "stopped"
    step(doc, e, status=409)
    answer(doc, e, q, "negative", http=409)
    doc("PATCH", f"/encounters/{e}/questions/{q['id']}", {"status": "rejected"})
    doc("POST", f"/encounters/{e}/question-mode", {"on": True})
    assert step(doc, e)["interview"]["state"] == "stopped"  # showing chosen questions does not start it again
    begin(doc, e, ["course", "past"])
    w = step(doc, e)
    while w["interview"]["state"] == "asking":
        assert waiting(w)[0]["topic"] == "past"
        answer(doc, e, waiting(w)[0])
        w = step(doc, e)
    assert states(w) == {"past": "known", "course": "unclear"}
    other("POST", f"/encounters/{e}/interview", {"topics": ["past"]}, status=404)
    other("POST", f"/encounters/{e}/interview/next", status=404)


def test_a_critical_answer_ends_the_questions_at_once(doc, visit):
    _, e = visit("Chest pain", days=1)
    begin(doc, e, ["symptoms", "past"])
    q = waiting(step(doc, e))[0]
    w = answer(doc, e, q, text="Chest pain with sweating, and it spreads to my left arm. I am short of breath")
    assert [a for a in w["alerts"] if a["severity"] == "critical"], w["alerts"]
    assert w["interview"]["state"] == "alert"
    assert not waiting(step(doc, e))
    assert begin(doc, e, ["past"])["interview"]["state"] == "asking"  # the doctor has seen it and goes on
    assert waiting(step(doc, e))


def test_topics_and_the_off_switch(doc, visit, monkeypatch):
    _, e = visit(sex="female", age=30)
    assert "pregnancy" in [t["key"] for t in doc("GET", f"/encounters/{e}")["interview_topics"]]
    doc("POST", f"/encounters/{e}/interview", {"topics": ["nonsense"]}, status=422)
    doc("POST", f"/encounters/{e}/interview", {"topics": []}, status=422)
    monkeypatch.setattr(get_settings(), "features_off", "continuous_questions")
    doc("POST", f"/encounters/{e}/interview", {"topics": ["past"]}, status=409)


def test_what_was_said_aloud_is_not_asked_again(doc, visit, heard):  # noqa: F811
    _, e = visit()
    heard.say = "It gets worse every evening. Do you have chest pain?"
    record(doc, e, sound())
    begin(doc, e, ["course", "warning"])
    heard.ai = says({"course": "worse every evening", "warning": "do you have chest pain"}, ("warning", "Do you cough up blood?"), ["course", "warning"])
    w = step(doc, e)
    assert states(w) == {"course": "known", "warning": "missing"}  # the doctor's own question proves nothing


@pytest.mark.parametrize("quote, ok", [("5 days", True), ("worse at night", True), ("a", False), ("", False), ("better at night", False), ("orse at nigh", False)])
def test_a_quote_must_be_in_the_record(quote, ok):
    assert interview.said(quote, "Fever for 5 days,\nworse at NIGHT.") is ok
