import json
from datetime import date, timedelta

import httpx
import pytest

from app.ai import providers
from app.ai.deidentify import scrub
from app.ai.schemas import HistoryOutput, ReasoningOutput
from app.config import get_settings
from app.models import Patient

ORDER = {"drug": "Paracetamol", "strength": "500 mg", "dose": "1 tablet", "route": "Oral", "frequency": "Three times daily", "duration": "3 days"}


def test_registration(doc):
    a = doc("POST", "/patients", {"name": "Same Name", "abha_id": "98-7654-3210-9876"})
    b = doc("POST", "/patients", {"name": "Same Name"})
    assert a["local_id"] != b["local_id"] and a["id"] != b["id"]  # never merged
    assert (a["abha_status"], b["abha_status"], b["allergy_status"]) == ("entered_not_verified", "not_provided", "unknown")
    assert len(doc("POST", "/patients/similar", {"name": "same name"})) >= 2
    doc("POST", "/patients", {"name": "Bad", "abha_id": "123"}, status=422)
    assert [p["id"] for p in doc("GET", "/patients?q=98-7654-3210-9876")] == [a["id"]]


def test_history_correction_keeps_original(doc):
    p = doc("POST", "/patients", {"name": "History"})["id"]
    m = doc("POST", f"/patients/{p}/medications", {"drug": "Amlodipine", "strength": "5 mg"})
    assert m["status"] == "unverified"
    m = doc("PUT", f"/patients/{p}/medications/{m['id']}", {"drug": "Amlodipine", "strength": "10 mg", "status": "current"})
    assert m["original"]["strength"] == "5 mg" and m["strength"] == "10 mg"
    kinds = [t["title"] for t in doc("GET", f"/patients/{p}")["timeline"]]
    assert "Medicine updated: Amlodipine" in kinds and "Patient registered" in kinds


def test_concurrent_edit_is_refused(doc, visit):
    _, e = visit()
    doc("PATCH", f"/encounters/{e}", {"revision": 2, "plan": "First"})
    doc("PATCH", f"/encounters/{e}", {"revision": 2, "plan": "Second"}, status=409)
    assert doc("GET", f"/encounters/{e}")["encounter"]["plan"] == "First"


def test_questions_need_authorization_and_stay_unverified(doc, visit):
    _, e = visit()
    q = doc("POST", f"/encounters/{e}/questions/suggest")["questions"]
    assert q and all(x["status"] == "proposed" and x["answer_status"] == "unanswered" for x in q)
    url = f"/encounters/{e}/questions/{q[0]['id']}"
    doc("PATCH", url, {"answer_status": "negative"}, status=409)
    doc("PATCH", url, {"text": "What was the highest temperature?", "status": "authorized"})
    doc("PATCH", url, {"answer_status": "declined", "answered_by": "patient"}, status=409)  # mode is off
    doc("POST", f"/encounters/{e}/question-mode", {"on": True})
    w = doc("PATCH", url, {"answer_status": "declined", "answered_by": "patient"})
    x = w["questions"][0]
    assert (x["answer_status"], x["verified"], x["original_text"] == x["text"]) == ("declined", False, False)
    assert doc("PATCH", url, {"verified": True})["questions"][0]["verified"]


def test_yes_answer_reaches_safety_rules(doc, visit):
    _, e = visit("Chest pain")
    w = doc("POST", f"/encounters/{e}/questions", {"text": "Did you have sweating?"})
    w = doc("PATCH", f"/encounters/{e}/questions/{w['questions'][0]['id']}", {"answer_status": "answered", "answer": "Yes, a lot"})
    assert w["alerts"][0]["rule_id"] == "S-CHEST"


def test_srs_example_reasoning(doc, visit):
    _, e = visit(history="Productive cough. Reports breathlessness. No chest pain.")
    rev = doc("GET", f"/encounters/{e}")["encounter"]["revision"]
    doc("PATCH", f"/encounters/{e}", {"revision": rev, "examination": "Crackles heard"})
    r = doc("POST", f"/encounters/{e}/reasoning")["reasoning"]
    names = [s["content"]["condition"] for s in r["suggestions"] if s["kind"] == "differential"]
    assert names[0] == "Community-acquired pneumonia" and "Pulmonary tuberculosis" in names
    assert "Oxygen saturation" in r["output"]["missing_information"] and r["output"]["evidence"]
    assert "Acute coronary syndrome" not in names  # chest pain was denied
    s = r["suggestions"][0]
    doc("POST", f"/encounters/{e}/suggestions/{s['id']}", {"action": "modified"}, status=422)
    w = doc("POST", f"/encounters/{e}/suggestions/{s['id']}", {"action": "accepted"})
    assert w["encounter"]["assessment"] == ""  # accepting a suggestion never writes the diagnosis


def test_unknown_presentation_says_so(doc, visit):
    _, e = visit("Itchy elbow")
    out = doc("POST", f"/encounters/{e}/reasoning")["reasoning"]["output"]
    assert out["differentials"] == [] and not out["sufficient_information"]


def test_identifiers_are_removed():
    p = Patient(name="Ramesh Naik", address="12 Example Road, Panaji", local_id="GP-000001")
    out = scrub("Ramesh from Panaji, call +91 98765 43210 or r@x.com, ABHA 12-3456-7890-1234, GP-000001. Temp 101.4, BP 120/80", p)
    for secret in ("Ramesh", "Panaji", "98765", "r@x.com", "3456", "GP-000001"):
        assert secret not in out
    assert "101.4" in out and "120/80" in out


def _sarvam(monkeypatch, status=200, content="", seen=None):
    monkeypatch.setattr(get_settings(), "ai_provider", "sarvam")
    monkeypatch.setattr(get_settings(), "sarvam_api_key", "k")

    def post(url, json, timeout, headers):
        if seen is not None:
            seen.append(json)
        return httpx.Response(status, json={"choices": [{"finish_reason": "stop", "message": {"content": content}}]})
    monkeypatch.setattr(providers.httpx, "post", post)


def test_external_provider_gets_no_identifiers(doc, visit, monkeypatch):
    seen = []
    _sarvam(monkeypatch, content=json.dumps({"questions": [{"text": "Any travel?", "reason": "Exposure"}]}), seen=seen)
    _, e = visit(history="Zubeida came with her son. Phone 9876543210", name="Zubeida Verylongname", phone="+91 98765 43210", address="Hidden Lane")
    w = doc("POST", f"/encounters/{e}/questions/suggest")
    assert w["questions"][0]["text"] == "Any travel?" and w["ai"]["history"]["provider"] == "sarvam"
    sent = json.dumps(seen)
    for secret in ("Zubeida", "Verylongname", "98765", "Hidden Lane", "GP-0"):
        assert secret not in sent


@pytest.mark.parametrize("status,content,expected", [
    (200, "not json", "did not match"), (200, '{"questions": [], "extra": 1}', "did not match"), (401, "", "rejected the API key"),
    (402, "", "no remaining credit"), (429, "", "busy"), (500, "", "returned an error")])
def test_bad_ai_output_is_a_safe_error(doc, visit, monkeypatch, status, content, expected):
    _sarvam(monkeypatch, status, content)
    _, e = visit()
    w = doc("POST", f"/encounters/{e}/questions/suggest")
    assert w["ai"]["history"]["status"] == "failed" and expected in w["ai"]["history"]["error"] and w["questions"] == []


def test_confidence_percentages_and_false_citations_rejected():
    base = {"problem_representation": "x", "sufficient_information": True, "differentials": [], "red_flags": [], "investigations": [],
            "management": [], "missing_information": [], "uncertainty": "", "limitations": ""}
    ReasoningOutput(**base | {"uncertainty": "SpO2 of 94% recorded"})
    for bad in ("80% confidence", "probability of 70%"):
        with pytest.raises(ValueError):
            ReasoningOutput(**base | {"uncertainty": bad})
    from app.ai.gateway import _check_references
    out = _check_references("reasoning", {"investigations": [{"evidence_refs": ["K1", "K9"]}]}, [{"ref": "K1"}])
    assert out["investigations"][0]["evidence_refs"] == ["K1"]


def test_schemas_are_strict_enough_for_structured_output():
    for schema in (HistoryOutput, ReasoningOutput):
        js = schema.model_json_schema()
        for obj in [js, *js["$defs"].values()]:
            assert obj["additionalProperties"] is False and set(obj["required"]) == set(obj["properties"])


def test_medication_checks(doc, visit):
    p, e = visit()
    doc("POST", f"/patients/{p}/allergies", {"substance": "Penicillin", "reaction": "Rash"})
    doc("POST", f"/patients/{p}/medications", {"drug": "Warfarin", "status": "current"})
    for drug in ("Augmentin 625", "Brufen", "Imaginarium"):
        doc("POST", f"/encounters/{e}/orders", ORDER | {"drug": drug, "duration": "" if drug == "Brufen" else "3 days"})
    c = doc("POST", f"/encounters/{e}/medication-check")["medication_check"]
    titles = {(f["check"], f["status"], f["title"]) for f in c["findings"]}
    assert ("allergy", "warning", "Augmentin 625: same group as a recorded allergy") in titles
    assert ("interaction", "warning", "Brufen with Warfarin (current medicine)") in titles
    assert ("completeness", "warning", "Brufen: details missing") in titles
    unchecked = [f for f in c["findings"] if f["status"] == "not_checked"]
    assert any("Imaginarium" in f["detail"] for f in unchecked) and any(f["check"] == "dose" for f in unchecked)
    assert "safe" not in json.dumps(c["findings"]).lower()
    doc("POST", f"/encounters/{e}/medication-check/{c['id']}/review", {}, status=422)  # critical warning needs a reason
    doc("POST", f"/encounters/{e}/medication-check/{c['id']}/review", {"decision_note": "Will change"})
    w = doc("POST", f"/encounters/{e}/orders", ORDER)
    assert w["medication_check"]["outdated"] and any("medication check" in b for b in w["blockers"])


def test_unknown_allergy_status_is_not_checked(doc, visit):
    _, e = visit()
    doc("POST", f"/encounters/{e}/orders", ORDER)
    f = doc("POST", f"/encounters/{e}/medication-check")["medication_check"]["findings"]
    assert any(x["title"] == "Allergies: not checked" for x in f)


def _finish(doc, e, **fields):
    w = doc("GET", f"/encounters/{e}")
    doc("PATCH", f"/encounters/{e}", {"revision": w["encounter"]["revision"], "assessment": "Viral illness", "plan": "Rest and fluids", **fields})
    doc("POST", f"/encounters/{e}/review")
    for k in ("soap", "instructions"):
        doc("POST", f"/encounters/{e}/notes/{k}/approve")
    return doc("POST", f"/encounters/{e}/finalize")


def test_full_workflow_to_amendment(doc, visit):
    day = (date.today() + timedelta(days=5)).isoformat()
    p, e = visit(allergy_status="none_known", phone="+91 98765 00000", contact_permissions={"sms": True})
    doc("POST", f"/encounters/{e}/finalize", status=409)
    doc("POST", f"/encounters/{e}/review", status=409)
    w = doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 90, "pulse": 88}})
    w = doc("PATCH", f"/encounters/{e}", {"revision": w["encounter"]["revision"], "assessment": "Viral illness", "plan": "Rest", "follow_up_date": day})
    assert w["blockers"] == ["Respond to 1 critical alert."]
    doc("POST", f"/encounters/{e}/alerts/{w['alerts'][0]['id']}/acknowledge", {"disposition": "Repeated, 97%"})
    w = doc("POST", f"/encounters/{e}/review")
    soap = w["notes"]["soap"]["content"]
    assert "Temperature: not recorded" in soap["objective"] and "SpO₂: 90 %" in soap["objective"]
    assert "History: not recorded" in soap["subjective"] and "no known allergies" in soap["subjective"]
    doc("PATCH", f"/encounters/{e}", {"revision": w["encounter"]["revision"], "plan": "Sneaky"}, status=409)
    doc("POST", f"/encounters/{e}/notes/soap/approve")
    w = doc("PUT", f"/encounters/{e}/notes/soap", {"content": soap | {"plan": "Rest. Edited."}})
    assert w["notes"]["soap"]["status"] == "draft"  # an edit cancels approval
    doc("POST", f"/encounters/{e}/finalize", status=409)
    doc("POST", f"/encounters/{e}/reminders", {"channel": "sms"}, status=409)
    for k in ("soap", "instructions"):
        doc("POST", f"/encounters/{e}/notes/{k}/approve")
    w = doc("POST", f"/encounters/{e}/finalize")
    assert w["encounter"]["status"] == "finalized" and w["notes"]["soap"]["content"]["plan"] == "Rest. Edited."

    # Finalized means locked, for people and for AI.
    for method, path, body in (("PATCH", "", {"revision": 9, "plan": "x"}), ("PUT", "/vitals", {"values": {"pulse": 1e2}}),
                               ("POST", "/reasoning", None), ("POST", "/orders", ORDER), ("POST", "/questions", {"text": "Why now?"})):
        doc(method, f"/encounters/{e}{path}", body, status=409)

    doc("POST", f"/encounters/{e}/reminders", {"channel": "email"}, status=409)  # no permission
    m = doc("POST", f"/encounters/{e}/reminders", {"channel": "sms"})["messages"][0]
    assert m["status"] == "scheduled" and "Viral" not in m["body"] and "Test Person" not in m["body"]
    from app.db import utcnow
    m2 = doc("POST", f"/encounters/{e}/reminders", {"channel": "sms", "send_at": utcnow().isoformat()})["messages"][1]
    assert m2["status"] == "simulated"

    w = doc("POST", f"/encounters/{e}/amend", {"reason": "Wrong side recorded"})
    assert w["encounter"]["status"] == "draft" and w["messages"][0]["status"] == "cancelled"
    _finish(doc, e, plan="Corrected plan")
    v = doc("GET", f"/encounters/{e}/versions")
    assert [x["number"] for x in v] == [1, 2] and v[0]["snapshot"]["encounter"]["plan"] == "Rest" and v[1]["reason"] == "Wrong side recorded"
    export = doc("GET", f"/patients/{p}/export")
    assert {"Patient", "Encounter", "Observation", "Composition"} <= {x["resource"]["resourceType"] for x in export["entry"]}


def test_unreviewed_answers_stay_out_of_the_note(doc, visit):
    _, e = visit()
    w = doc("POST", f"/encounters/{e}/questions", {"text": "Any travel?"})
    url = f"/encounters/{e}/questions/{w['questions'][0]['id']}"
    doc("POST", f"/encounters/{e}/question-mode", {"on": True})
    doc("PATCH", url, {"answer_status": "answered", "answer": "Went to Mumbai", "answered_by": "patient"})
    s = _finish(doc, e)["notes"]["soap"]["content"]["subjective"]
    assert "Mumbai" not in s and "1 patient answer(s) that have not been reviewed" in s


def test_dashboard(doc, visit):
    p, e = visit()
    d = doc("GET", "/dashboard")
    assert any(x["id"] == e for x in d["today"])


def test_incident_and_knowledge(doc, boss):
    doc("POST", "/admin/incidents", {"feature": "clinical_reasoning", "severity": "high", "description": "Missed an important cause"})
    i = boss("GET", "/admin/incidents")[0]
    boss("POST", f"/admin/incidents/{i['id']}/close", {"resolution": "Source updated"})
    k = boss("GET", "/admin/knowledge")[0]
    assert not k["approved"]
    boss("POST", f"/admin/knowledge/{k['id']}/approve", status=403)  # a business role cannot approve clinical content
    assert doc("POST", f"/admin/knowledge/{k['id']}/approve")["approved"]
    boss("GET", "/admin/system"), boss("GET", "/admin/rules"), boss("GET", "/admin/clinic"), boss("GET", "/admin/audit.csv")
