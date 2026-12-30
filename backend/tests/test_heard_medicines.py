"""Medicines the doctor says fill in the prescription, and wait for the doctor to save them."""
import pytest

from app.clinical import dictation
from .test_listening import heard, record, sound  # noqa: F401

SAID = "Take paracetamol 500 mg one tablet three times a day after food for five days."


def med(drug="Paracetamol", quotes=(SAID,), **kw):
    return {"drug": drug, "strength": "500 mg", "dose": "1 tablet", "route": "Oral", "frequency": "Three times daily", "duration": "5 days",
            "instructions": "After food", "quotes": list(quotes), "name_is_clear": True, "withdrawn": False} | kw


@pytest.fixture
def talk(doc, visit, heard):  # noqa: F811
    _, e = visit()

    def go(said, *meds, again=False):
        heard.say, heard.ai = said, {"medicines": list(meds)}
        record(doc, e, sound())
        doc("POST", f"/encounters/{e}/listening/medicines{'?again=true' if again else ''}")
        return doc("GET", f"/encounters/{e}")
    go.e, go.heard = e, heard
    return go


def order(m):
    return {k: m[k] for k in ("drug", *dictation.FIELDS)}


def test_what_the_doctor_says_waits_until_the_doctor_saves_it(doc, talk):
    ws = talk(SAID, med())
    (m,) = ws["heard_medicines"]
    assert ws["orders"] == [] and m["frequency"] == "Three times daily" and m["check"] == [] and "medicine heard" in " ".join(ws["blockers"])
    url = f"/encounters/{talk.e}/heard-medicines"
    doc("POST", url + "/save", {"items": [{"id": m["id"], "rev": m["rev"] + 1, "order": order(m)}]}, status=409)
    ws = doc("POST", url + "/save", {"items": [{"id": m["id"], "rev": m["rev"], "order": order(m) | {"duration": "3 days"}}]})
    assert ws["heard_medicines"] == [] and [(o["drug"], o["duration"]) for o in ws["orders"]] == [("Paracetamol", "3 days")]
    doc("POST", url + "/save", {"items": [{"id": m["id"], "rev": m["rev"], "order": order(m)}]}, status=409)  # a second tap
    # The same words again do not undo the doctor's correction.
    assert talk("Also drink water with this tablet.", med())["heard_medicines"] == []
    more = "Make the paracetamol for seven days."
    (m,) = talk(more, med(duration="7 days", quotes=[SAID, more]))["heard_medicines"]
    ws = doc("POST", url + "/save", {"items": [{"id": m["id"], "rev": m["rev"], "order": order(m)}]})
    assert [(o["drug"], o["duration"]) for o in ws["orders"]] == [("Paracetamol", "7 days")]  # changed, not added twice


def test_dismissed_and_withdrawn_medicines_stay_away(doc, talk):
    ibu = "Start ibuprofen 400 mg twice daily."
    ws = talk(f"{SAID} {ibu}", med(), med("Ibuprofen", [ibu], strength="400 mg", dose="", frequency="Twice daily", duration="", instructions=""))
    a, b = ws["heard_medicines"]
    ws = doc("POST", f"/encounters/{talk.e}/heard-medicines/dismiss", {"ids": [a["id"]]})
    assert [m["drug"] for m in ws["heard_medicines"]] == ["Ibuprofen"] and ws["orders"] == []
    ws = talk("No, leave out the ibuprofen tablet.", med(), med("Ibuprofen", ["No, leave out the ibuprofen tablet."], withdrawn=True, strength="", dose="", duration=""))
    assert ws["heard_medicines"] == []


def test_amounts_that_were_not_said_are_left_empty(talk):
    said = "Take the amoxicillin capsule for a week. Take it twice."
    (m,) = talk(said, med("Amoxicillin", said.split(". ")[:1], strength="500 mg", dose="1 capsule", frequency="Every 8 hours", duration="1 week", instructions=""),
                med("Azithromycin", ["Take azithromycin 500"]))["heard_medicines"]
    assert m["strength"] == "" and m["frequency"] == "" and m["duration"] == "1 week" and set(m["check"]) == {"strength", "frequency"}


def test_a_name_that_does_not_match_the_words_is_marked():
    line = dictation.checked([med("Metformin")], SAID)[0]
    assert line["check"] == ["drug"]
    assert dictation.checked([med("Dolo", ["Take crocin 500 one tablet three times a day after food for five days."])],
                             "Take crocin 500 one tablet three times a day after food for five days.")[0]["check"] == []


def test_ai_is_asked_only_when_medicines_are_mentioned(doc, talk):
    asked = lambda: sum(p.endswith("/chat/completions") for p, _ in talk.heard.sent)  # noqa: E731
    talk("I have had fever since Monday.")
    assert asked() == 0
    talk(SAID, med())
    assert asked() == 1
    doc("POST", f"/encounters/{talk.e}/listening/medicines")
    assert asked() == 1
    doc("POST", f"/encounters/{talk.e}/listening/medicines?again=true")
    assert asked() == 2


def test_a_deleted_recording_takes_the_waiting_medicines_with_it(doc, talk):
    talk(SAID, med())
    for r in doc("GET", f"/encounters/{talk.e}/listening")["recordings"]:
        doc("POST", f"/recordings/{r['id']}/delete", {"reason": "Patient asked"})
    assert doc("GET", f"/encounters/{talk.e}")["heard_medicines"] == []


def test_the_demonstration_finds_plain_sentences():
    found = dictation.without_ai("Do you take metformin? I take aspirin 75 mg daily. " + SAID + " Stop ibuprofen 400 mg.")
    assert [(m["drug"], m["strength"], m["frequency"], m["duration"]) for m in found] == [("Paracetamol", "500 mg", "Three times daily", "5 days")]
    assert dictation.checked(found, SAID)[0]["check"] == []


def test_it_can_be_switched_off(doc, talk, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "features_off", "spoken_medicines")
    assert talk(SAID, med())["heard_medicines"] == []
    doc("POST", f"/encounters/{talk.e}/listening/medicines?again=true", status=409)
