"""Rule behaviour: boundaries, missing values, conflicts, units, negation and false alarms (SRS 10.2)."""
import pytest

from app.clinical.safety import RULES, Facts, evaluate


def ids(age=45, text="", **vitals):
    return {r.id for r, _ in evaluate(Facts(age=age, vitals=vitals, text=text))}


@pytest.mark.parametrize("vital,value,expected", [
    ("spo2", 91, "V-SPO2-CRIT"), ("spo2", 92, "V-SPO2-IMP"), ("spo2", 93, "V-SPO2-IMP"), ("spo2", 94, None),
    ("resp_rate", 25, "V-RR-CRIT"), ("resp_rate", 24, "V-RR-IMP"), ("resp_rate", 21, "V-RR-IMP"), ("resp_rate", 20, None),
    ("resp_rate", 9, None), ("resp_rate", 8, "V-RR-CRIT"),
    ("systolic", 90, "V-SBP-CRIT"), ("systolic", 91, None), ("systolic", 179, None), ("systolic", 180, "V-BP-HIGH"),
    ("diastolic", 119, None), ("diastolic", 120, "V-BP-HIGH"),
    ("pulse", 131, "V-HR-CRIT"), ("pulse", 130, "V-HR-IMP"), ("pulse", 110, None), ("pulse", 41, None), ("pulse", 40, "V-HR-CRIT"),
    ("temperature", 35.0, "V-TEMP-LOW"), ("temperature", 35.1, None), ("temperature", 39.0, None), ("temperature", 39.1, "V-TEMP-HIGH"),
])
def test_vital_boundaries(vital, value, expected):
    assert ids(**{vital: value}) == ({expected} if expected else set())


def test_missing_values_never_trigger_or_reassure():
    assert ids() == set()


def test_conflicting_blood_pressure():
    assert "D-BP-CONFLICT" in ids(systolic=100, diastolic=110)


def test_children_do_not_get_adult_limits_but_are_told():
    assert ids(age=4, resp_rate=30) == {"D-AGE-SCOPE"}
    assert ids(age=None, spo2=88) == {"D-AGE-SCOPE", "V-SPO2-CRIT"}  # unknown age still alerts


@pytest.mark.parametrize("text,expected", [
    ("Chest pain with sweating", "S-CHEST"), ("Severe chest pain radiating to left arm", "S-CHEST"),
    ("Chest pain. No sweating, no breathlessness", None), ("No chest pain. Sweating at night", None),
    ("Fever. Neck stiffness present", "S-MENING"), ("Fever, no neck stiffness", None),
    ("Sudden slurred speech since morning", "S-STROKE"), ("Patient is drowsy", "S-CONSCIOUS"), ("Not drowsy or confused", None),
    ("Coughing up blood", "S-BLEED"), ("Denies haemoptysis", None), ("28 weeks pregnant with vaginal bleeding", "S-PREG"),
    ("Has suicidal thoughts", "S-SELFHARM"), ("No fever but patient is confused", "S-CONSCIOUS"), ("Mild cold for two days", None),
])
def test_text_rules(text, expected):
    assert ids(text=text) == ({expected} if expected else set())


def test_unclear_negation_errs_towards_alerting():
    assert "S-CONSCIOUS" in ids(text="No fever, confused since morning")


def test_every_rule_is_documented_and_marked_unvalidated():
    assert len({r.id for r in RULES}) == len(RULES)
    assert all(r.condition and r.action and r.source and r.version and r.owner for r in RULES)


def test_alert_lifecycle(doc, visit):
    _, e = visit()
    w = doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 88}})
    a = w["alerts"][0]
    assert (a["rule_id"], a["status"], a["trigger"]) == ("V-SPO2-CRIT", "active", "SpO₂ 88 %")
    assert "not clinically validated" in a["rule_status"]
    doc("POST", f"/encounters/{e}/alerts/{a['id']}/acknowledge", {"disposition": ""}, status=422)
    doc("POST", f"/encounters/{e}/alerts/{a['id']}/acknowledge", {"disposition": "Oxygen given, repeating"})
    w = doc("PATCH", f"/encounters/{e}", {"revision": w["encounter"]["revision"], "history": "Unchanged finding"})
    assert w["alerts"][0]["status"] == "acknowledged"  # not raised again for the same finding
    w = doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 85}})
    assert [x["status"] for x in w["alerts"]] == ["active", "no_longer_triggered"]  # a worse value needs a new response


def test_rules_run_when_ai_is_down(doc, visit, monkeypatch):
    from app.ai import gateway
    monkeypatch.setattr(gateway.providers, "get_provider", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    _, e = visit("Chest pain with sweating")
    w = doc("POST", f"/encounters/{e}/reasoning")
    assert w["ai"]["reasoning"]["status"] == "failed" and w["reasoning"] is None
    assert w["alerts"][0]["rule_id"] == "S-CHEST" and w["encounter"]["complaint"] == "Chest pain with sweating"


def test_impossible_values_rejected(doc, visit):
    _, e = visit()
    r = doc("PUT", f"/encounters/{e}/vitals", {"values": {"temperature": 101}}, status=422)
    assert "between 25 and 45" in r["detail"] and "101" not in r["detail"]
