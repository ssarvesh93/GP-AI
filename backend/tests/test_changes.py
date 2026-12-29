"""Alert limits, spoken values, reports read by AI, mismatch warnings, cases without identity, and updates."""
import io
import json
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest
from PIL import Image

from app import manage
from app.clinical import areas, consistency, safety
from app.config import get_settings
from app.models import CaseCode, CaseRecord, Observation
from app.version import VERSION

from .test_labs import REPORT, _upload, pdf
from .test_listening import heard, record, sound  # noqa: F401

MODEL = {"kind": "imaging_report", "readable": True, "name_printed": "", "report_date": "2026-11-12", "summary": "Chest X-ray with a right lower zone opacity.",
         "values": [], "findings": [{"text": "Right lower zone opacity", "importance": "important"}], "fits_case": ["Fits fever and cough"], "to_check": []}


def photo(color="white"):
    out = io.BytesIO()
    im = Image.new("RGB", (3000, 2000), color)
    exif = Image.Exif()
    exif[0x010F] = "SecretCamera"
    im.save(out, "JPEG", exif=exif)
    return out.getvalue()


def active(w):
    return {a["rule_id"]: a for a in w["alerts"] if a["status"] == "active"}


# --- Alert limits ---

def test_default_limits_are_unchanged():
    ids = lambda **v: {r.id for r, _ in safety.evaluate(safety.Facts(age=40, vitals=v))}  # noqa: E731
    for key, at, off in (("spo2", 91, 94), ("resp_rate", 25, 20), ("systolic", 90, 91), ("pulse", 131, 110), ("temperature", 39.1, 39)):
        assert ids(**{key: at}) and not ids(**{key: off})
    assert ids(spo2=92) == {"V-SPO2-IMP"} and ids(spo2=91) == {"V-SPO2-CRIT"} and ids(pulse=111) == {"V-HR-IMP"}
    assert safety.problems(safety.DEFAULTS) == []
    assert "91% or below" in safety.describe(next(r for r in safety.RULES if r.id == "V-SPO2-CRIT"))


def test_doctor_changes_a_limit_and_puts_it_back(doc, other, boss, visit):
    _, e = visit()
    w = doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 90}})
    assert "V-SPO2-CRIT" in active(w)
    out = doc("PUT", "/safety-limits", {"values": {"spo2_critical": 88}, "reason": "COPD clinic"})
    row = next(x for x in out["limits"] if x["key"] == "spo2_critical")
    assert (row["value"], row["default"], row["changed"]["reason"]) == (88, 91, "COPD clinic")
    a = active(doc("GET", f"/encounters/{e}"))  # the open consultation is checked again at once
    assert "V-SPO2-CRIT" not in a and "limits set by this clinic: low oxygen saturation 88 %" in a["V-SPO2-IMP"]["trigger"]
    assert next(x for x in other("GET", "/safety-limits")["limits"] if x["key"] == "spo2_critical")["value"] == 91  # another clinic
    assert any("88% or below" in r["condition"] for r in doc("GET", "/admin/rules")["rules"])
    out = doc("PUT", "/safety-limits", {"values": {"spo2_critical": None}, "reason": "Back to default"})
    assert next(x for x in out["limits"] if x["key"] == "spo2_critical")["changed"] is None
    assert out["history"][0]["value"] == 88 and out["history"][0]["ended_at"]
    assert "V-SPO2-CRIT" in active(doc("GET", f"/encounters/{e}"))
    assert [x["action"] for x in boss("GET", "/admin/audit?action=safety.limit")] == ["safety.limit_change"] * 2


@pytest.mark.parametrize("values", [{"spo2_critical": 50}, {"spo2_critical": 94}, {"nonsense": 1}, {"temperature_high": 45}])
def test_unsafe_limits_are_refused(doc, values):
    doc("PUT", "/safety-limits", {"values": values, "reason": "trying"}, status=422)
    assert all(x["changed"] is None for x in doc("GET", "/safety-limits")["limits"])


def test_only_doctors_change_limits(boss):
    boss("PUT", "/safety-limits", {"values": {"spo2_critical": 88}, "reason": "trying"}, status=403)


# --- Spoken values ---

def test_spoken_values_wait_until_the_doctor_saves_them(doc, visit, heard):
    _, e = visit()
    heard.say = "Your oxygen is"
    r, _ = record(doc, e, sound(), stop=False)
    heard.say = "eighty nine percent. Temperature is 101.2."
    before = doc("GET", f"/encounters/{e}")["encounter"]["revision"]
    out = doc("POST", f"/recordings/{r}/parts?seq=2", files={"file": ("a.wav", sound(tone=300))})
    w = doc("GET", f"/encounters/{e}")
    assert w["vitals"] == {} and w["encounter"]["revision"] == before and "SpO₂" in w["missing"]
    assert {k: v["value"] for k, v in w["heard_waiting"].items()} == {"spo2": 89, "temperature": 38.4}
    assert out["heard_waiting"] == sorted(v["id"] for v in w["heard_waiting"].values())  # the screen sees that something was heard
    assert "89 percent" in w["heard_waiting"]["spo2"]["quote"] and "V-SPO2-CRIT" not in active(w)
    assert "Low oxygen saturation" in [a["title"] for a in w["heard_alerts"]]  # but the doctor is warned at once
    assert "Save or dismiss the 2 values heard in the conversation." in w["blockers"]
    w = doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 89}, "heard": [w["heard_waiting"]["spo2"]["id"]]})
    assert (w["vitals"]["spo2"]["value"], w["vitals"]["spo2"]["verification"]) == (89, "confirmed") and set(w["heard_waiting"]) == {"temperature"}
    assert "V-SPO2-CRIT" in active(w) and w["heard_alerts"] == [] and w["vitals"]["spo2"]["quote"]
    w = doc("PUT", f"/encounters/{e}/vitals", {"values": {"temperature": None}})  # dismissed
    assert w["heard_waiting"] == {} and set(w["vitals"]) == {"spo2"} and not any("heard" in b for b in w["blockers"])


def test_a_saved_value_stays_until_the_doctor_chooses(doc, visit, heard, db_a):
    _, e = visit()
    doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 97}})
    heard.say = "Oxygen is 88."
    r, _ = record(doc, e, sound(), stop=False)
    first = doc("GET", f"/encounters/{e}")
    assert first["vitals"]["spo2"]["value"] == 97 and first["heard_waiting"]["spo2"]["value"] == 88
    heard.say = "Oxygen is 86 now."
    doc("POST", f"/recordings/{r}/parts?seq=2", files={"file": ("a.wav", sound(tone=300))})
    # The doctor corrects the value while the newer one is not on the screen yet: it must not be lost.
    w = doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 96}, "heard": [first["heard_waiting"]["spo2"]["id"]]})
    assert w["vitals"]["spo2"]["value"] == 96 and w["heard_waiting"]["spo2"]["value"] == 86
    w = doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 86}})
    assert w["vitals"]["spo2"]["value"] == 86 and w["heard_waiting"] == {}
    heard.say = "Pulse is 120."
    doc("POST", f"/recordings/{r}/parts?seq=3", files={"file": ("a.wav", sound(tone=350))})
    doc("POST", f"/recordings/{r}/delete", {"reason": "Patient asked"})
    w = doc("GET", f"/encounters/{e}")
    assert w["heard_waiting"] == {} and set(w["vitals"]) == {"spo2"}
    assert all(o.heard is None for o in db_a.query(Observation).filter_by(encounter_id=e))


def test_values_saved_by_the_version_before_wait_in_open_visits(doc, visit, heard, db_a):
    pid, e = visit()
    doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 88}})
    db_a.query(Observation).filter_by(encounter_id=e).update({"verification": "heard", "source": "Heard in conversation"})
    db_a.commit()
    w = doc("GET", f"/encounters/{e}")
    assert w["vitals"] == {} and w["heard_waiting"]["spo2"]["value"] == 88
    w = doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": 88}})
    assert w["vitals"]["spo2"]["verification"] == "confirmed" and w["heard_waiting"] == {}


def test_values_noticed_by_the_ai_fill_gaps_only(doc, visit, heard):
    _, e = visit()
    heard.say = "The finger thing says ninety one percent. My pulse was 140 yesterday."
    record(doc, e, sound())
    waiting = lambda: {k: v["value"] for k, v in doc("GET", f"/encounters/{e}")["heard_waiting"].items()}  # noqa: E731
    assert waiting() == {}
    heard.ai = {"questions": [], "warning_signs": [], "considerations": [], "measurements": [
        {"name": "spo2", "value": 91, "quote": "The finger thing says ninety one percent"},
        {"name": "pulse", "value": 140, "quote": "My pulse was 140 yesterday"}, {"name": "temperature", "value": 39, "quote": "Temperature is 39"}]}
    doc("POST", f"/encounters/{e}/listening/suggest")
    assert waiting() == {"spo2": 91}  # the past value and the invented quote are left out
    doc("PUT", f"/encounters/{e}/vitals", {"values": {"spo2": None}})
    doc("POST", f"/encounters/{e}/listening/suggest")
    assert waiting() == {}  # what the doctor dismissed does not come back


# --- Reports read by AI ---

def test_text_report_is_read_without_the_name(doc, visit, heard):
    _, e = visit()
    d = _upload(doc, e, pdf([*REPORT, "Referred by Dr Somebody", "Impression: mild anaemia for Test Person"]))["documents"][0]
    heard.ai = MODEL | {"values": [{"name": "Haemoglobin", "value": "11.2", "unit": "g/dL", "range_from": 13, "range_to": 17},
                                   {"name": "Ferritin", "value": "999", "unit": "ng/mL", "range_from": 10, "range_to": 200}]}
    out = doc("POST", f"/documents/{d['id']}/read")
    path, sent = heard.sent[-1]
    asked = json.dumps(sent["json"])
    assert path == "/v1/chat/completions" and "Creatinine 0.9" in asked
    assert "Test Person" not in asked and "Somebody" not in asked and "image_url" not in asked
    assert out["analysis"]["read_as"] == "text" and out["analysis_status"] == "done"
    assert len(out["labs"]) == 6  # the known value is not doubled, and one that is not in the text is thrown away


def test_scan_is_read_as_a_picture(doc, visit, heard, db_a):
    _, e = visit()
    d = _upload(doc, e, photo(), "xray.jpg")["documents"][0]
    heard.ai = MODEL | {"name_printed": "Somebody Else", "values": [{"name": "Haemoglobin", "value": "9.1", "unit": "g/dL", "range_from": 13, "range_to": 17}]}
    out = doc("POST", f"/documents/{d['id']}/read")
    path, sent = heard.sent[-1]
    picture = sent["json"]["messages"][1]["content"][0]["image_url"]["url"]
    assert path == "/v2/chat/completions" and sent["json"]["model"] == "gemma4" and picture.startswith("data:image/jpeg;base64,")
    import base64
    raw = base64.b64decode(picture.split(",")[1])
    assert b"SecretCamera" not in raw and max(Image.open(io.BytesIO(raw)).size) <= 1568
    assert "does not match this patient" in out["analysis"]["to_check"][0] and "Somebody" not in json.dumps(out)
    assert (out["labs"][0]["certainty"], out["labs"][0]["status"], out["labs"][0]["flag"]) == ("uncertain", "proposed", "low")
    # The finding helps the next AI answer, labelled as unchecked, and reaches the note only after the doctor's review.
    heard.ai = {"mismatches": []}
    doc("PATCH", f"/encounters/{e}", {"revision": doc("GET", f"/encounters/{e}")["encounter"]["revision"], "assessment": "Gastritis", "plan": "Rest"})
    doc("POST", f"/encounters/{e}/mismatches")
    assert '\\"reviewed_by_doctor\\": false' in json.dumps(heard.sent[-1][1]["json"])
    assert doc("POST", f"/documents/{d['id']}/read/review")["analysis_reviewed_at"]
    w = doc("POST", f"/encounters/{e}/review")
    assert "right lower zone opacity" in w["notes"]["soap"]["content"]["objective"]


def test_a_failed_reading_keeps_the_file(doc, visit, heard, monkeypatch):
    _, e = visit()
    d = _upload(doc, e, photo("grey"), "scan.jpg")["documents"][0]
    heard.status = 500
    doc("POST", f"/documents/{d['id']}/read", status=502)
    w = doc("GET", f"/encounters/{e}")["documents"][0]
    assert w["analysis_status"] == "failed" and w["analysis_error"]
    doc("GET", f"/documents/{d['id']}/file")
    heard.status = 200
    monkeypatch.setattr(get_settings(), "ai_read_images", False)
    sent = len(heard.sent)
    doc("POST", f"/documents/{d['id']}/read", status=409)
    assert len(heard.sent) == sent


def test_a_scanned_pdf_becomes_pictures():
    from app.clinical.pages import UnreadableFile, pictures
    out, total = pictures(pdf(["one page"]), "application/pdf")
    assert total == 1 and out[0].startswith(b"\xff\xd8")
    with pytest.raises(UnreadableFile):
        pictures(b"%PDF-broken", "application/pdf")


def test_another_clinic_cannot_have_a_report_read(doc, other, visit):
    _, e = visit()
    d = _upload(doc, e, photo("blue"), "x.jpg")["documents"][0]
    other("POST", f"/documents/{d['id']}/read", status=404)


# --- Mismatches ---

def case(**kw):
    base = dict(age=40, sex="female", diagnosis="", findings="", conditions=[], vitals={}, limits=safety.DEFAULTS, labs={}, medicines=[])
    return [x["title"] for x in consistency.check(consistency.Case(**(base | kw)))]


@pytest.mark.parametrize("kw,expected", [
    (dict(diagnosis="Viral fever", medicines=[("Azithromycin", True)]), "Azithromycin: antibiotic with a viral diagnosis"),
    (dict(diagnosis="Dengue", medicines=[("Ibuprofen", True)]), "Ibuprofen: bleeding risk in dengue"),
    (dict(conditions=["Asthma"], medicines=[("Propranolol", True)]), "Propranolol: asthma or COPD"),
    (dict(findings="12 weeks pregnant", medicines=[("Enalapril", True)]), "Enalapril: pregnancy"),
    (dict(vitals={"systolic": 84}, medicines=[("Amlodipine", False)]), "Amlodipine (current medicine): blood pressure is low"),
    (dict(labs={"creatinine": ("high", "Creatinine 3.1 mg/dL")}, medicines=[("Metformin", False)]), "Metformin (current medicine): kidney function"),
    (dict(diagnosis="Anaemia", labs={"haemoglobin": ("within", "Haemoglobin 14 g/dL")}), "Anaemia: the haemoglobin is within the report's range"),
])
def test_fixed_checks_find_mismatches(kw, expected):
    assert expected in case(**kw)


@pytest.mark.parametrize("kw", [
    dict(diagnosis="Viral fever with bacterial sinusitis", medicines=[("Azithromycin", True)]), dict(diagnosis="Viral fever", medicines=[("Paracetamol", True)]),
    dict(findings="Not pregnant", medicines=[("Enalapril", True)]), dict(findings="No bleeding", medicines=[("Warfarin", True)]),
    dict(diagnosis="Hypertension", medicines=[("Amlodipine", True)]), {}])
def test_fixed_checks_stay_quiet(kw):
    assert case(**kw) == []


def test_ai_check_and_the_doctors_answer(doc, visit, heard):
    _, e = visit(complaint="Burning urination")
    doc("POST", f"/encounters/{e}/mismatches", status=422)
    w = doc("PATCH", f"/encounters/{e}", {"revision": 2, "assessment": "Migraine"})
    assert w["mismatches"]["worth_checking"] and w["mismatches"]["ai"] is None
    item = {"kind": "diagnosis_and_findings", "severity": "important", "title": "Migraine does not explain burning urination", "detail": "d",
            "based_on": ["Burning urination"], "consider": "Check the urine."}
    heard.ai = {"mismatches": [item]}
    m = doc("POST", f"/encounters/{e}/mismatches")["mismatches"]["ai"]
    assert m["items"][0]["title"] == item["title"] and not m["outdated"]
    w = doc("POST", f"/encounters/{e}/suggestions/{m['items'][0]['id']}", {"action": "rejected", "note": "Two problems"})
    assert w["mismatches"]["ai"]["items"][0]["action"] == "rejected"
    w = doc("PATCH", f"/encounters/{e}", {"revision": w["encounter"]["revision"], "plan": "Fluids"})
    assert w["mismatches"]["ai"]["outdated"]
    assert doc("POST", f"/encounters/{e}/mismatches")["mismatches"]["ai"]["items"][0]["action"] == "rejected"  # not asked twice


# --- Cases without identity ---

def finish(doc, e, assessment):
    w = doc("GET", f"/encounters/{e}")
    w = doc("PATCH", f"/encounters/{e}", {"revision": w["encounter"]["revision"], "assessment": assessment, "plan": "Rest"})
    for a in active(w).values():
        doc("POST", f"/encounters/{e}/alerts/{a['id']}/acknowledge", {"disposition": "Seen"})
    doc("POST", f"/encounters/{e}/review")
    for kind in ("soap", "instructions"):
        doc("POST", f"/encounters/{e}/notes/{kind}/approve")
    return doc("POST", f"/encounters/{e}/finalize")


def test_a_finished_visit_leaves_a_case_without_identity(doc, visit, db_a):
    pid, e = visit(complaint="Fever and rash", history="No cough. Lives near Test Person's shop.", name="Zubin Example", phone="+91 90000 12345",
                   locality="Example Nagar 14", city="ponda", district="NORTH GOA", state="goa", country="india", pin_code="403401")
    doc("POST", f"/patients/{pid}/medications", {"drug": "Zubin's own mixture", "status": "current"})
    finish(doc, e, "Suspected dengue")
    c = db_a.query(CaseRecord).filter_by(case_key=areas.case_key(e)).one()
    codes = {(x.kind, x.code, x.certainty) for x in db_a.query(CaseCode).filter_by(case_id=c.id)}
    assert (c.age_band, c.sex, c.district, c.state, c.country, c.pin_area, c.place_source) == ("45-64", "male", "North Goa", "Goa", "India", "403", "patient")
    assert c.locality == "" and c.week.weekday() == 0  # the area contained the patient's own name, so it is left out
    assert codes == {("symptom", "fever", "stated"), ("symptom", "rash", "stated"), ("diagnosis", "dengue", "suspected"),
                     ("medicine_taken", "not_in_list", "stated")}
    everything = str([[getattr(c, k.key) for k in CaseRecord.__table__.columns if k.key != "clinic_id"], codes]).lower()
    for private in ("zubin", "90000", pid, e, "mixture"):
        assert private not in everything
    assert not {"patient_id", "encounter_id", "doctor_id", "created_at"} & {k.key for k in [*CaseRecord.__table__.columns, *CaseCode.__table__.columns]}
    # An amendment takes the case out, and finalizing puts one corrected case back.
    doc("POST", f"/encounters/{e}/amend", {"reason": "Result came"})
    db_a.expire_all()
    assert not db_a.query(CaseRecord).filter_by(case_key=areas.case_key(e)).count()
    finish(doc, e, "Malaria")
    again = db_a.query(CaseRecord).filter_by(case_key=areas.case_key(e)).one()
    assert {x.code for x in db_a.query(CaseCode).filter_by(case_id=again.id, kind="diagnosis")} == {"malaria"}


def test_monitor_counts_this_clinic_only(doc, other, visit):
    before = {x["code"]: x["recent"] for x in doc("GET", "/dashboard/areas")["illnesses"]}
    for n in range(3):
        _, e = visit(complaint="Loose motions", locality="Market Road")
        finish(doc, e, "Cholera")
    m = doc("GET", "/dashboard/areas")
    row = next(x for x in m["illnesses"] if x["code"] == "cholera")
    assert row["recent"] == before.get("cholera", 0) + 3 and row["rising"] and row["areas"][0] == {"name": "Market Road", "count": 3}
    assert len(m["weeks"]) == len(row["weeks"]) == 5
    assert not any(x["code"] == "cholera" for x in other("GET", "/dashboard/areas")["illnesses"])


def test_codes_from_the_doctors_words():
    assert areas.diagnoses("Dengue, viral fever") == {"dengue": "stated"}
    assert areas.diagnoses("Rule out malaria. Typhoid") == {"malaria": "suspected", "typhoid": "stated"}
    assert areas.diagnoses("Not malaria") == {"not_in_list": "stated"} and areas.diagnoses("") == {}
    assert areas.diagnoses("Rash, likely drug reaction") == {"drug_reaction": "suspected"}
    for _, _, words in [*areas.code_list()["symptom"].values(), *areas.code_list()["diagnosis"].values()]:
        re.compile(words)


# --- Updates ---

def test_status_needs_no_sign_in_and_shows_the_notice(doc):
    from fastapi.testclient import TestClient

    from app.main import app
    from app.notice import write_notice
    web = TestClient(app)
    write_notice("Restart at 9 pm")
    assert web.get("/api/status").json() == {"version": VERSION, "notice": "Restart at 9 pm"}
    write_notice("")
    assert web.get("/api/status").json()["notice"] == ""


def test_a_feature_can_be_switched_off(doc, visit, monkeypatch, heard):
    _, e = visit()
    monkeypatch.setattr(get_settings(), "features_off", "listening, mismatch_check")
    doc("POST", f"/encounters/{e}/recordings", {"consent": True, "language": "unknown"}, status=409)
    f = doc("GET", "/auth/me")["features"]
    assert f["listening"] is False and f["report_reading"] is True


def test_new_database_versions_only_add():
    """An update must never drop or rebuild a table, so that it is quick and can be undone."""
    for file in sorted((Path(manage.BACKEND_DIR) / "migrations" / "versions").glob("[0-9]*.py")):
        if file.name >= "0004":
            up = file.read_text(encoding="utf-8").split("def upgrade")[1].split("def downgrade")[0]
            assert not re.search(r"drop_|alter_column|rename|create_foreign_key|DELETE|UPDATE ", up), file.name
            for column in re.findall(r"add_column\(.*", up):
                assert "server_default" in column or "nullable=True" in column, column


@pytest.fixture
def old_database(tmp_path):
    """A database of the version before, with one record, handled by commands in their own process as start.py does."""
    import os
    env = os.environ | {"DATABASE_URL": f"sqlite:///{(tmp_path / 'gpai.db').as_posix()}", "STORAGE_DIR": str(tmp_path / "storage")}
    run = lambda *a: subprocess.run([sys.executable, *a], cwd=manage.BACKEND_DIR, env=env, capture_output=True, text=True)  # noqa: E731
    assert run("-m", "alembic", "upgrade", "0003").returncode == 0
    with closing(sqlite3.connect(tmp_path / "gpai.db")) as db, db:
        db.execute("INSERT INTO clinics (id, created_at, name, address, phone, timezone, hfr_id, privacy_notice_version, next_patient_no) "
                   "VALUES ('c1', '2026-01-01', 'Old clinic', '', '', 'Asia/Kolkata', '', '1', 1)")
    return tmp_path, run


def _names(folder):
    db = sqlite3.connect(folder / "gpai.db")
    try:
        return db.execute("SELECT name FROM clinics").fetchall(), db.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    finally:
        db.close()


def test_update_keeps_a_copy_and_can_be_undone(old_database):
    folder, run = old_database
    r = run("-m", "app.manage", "migrate")
    assert r.returncode == 0, r.stderr
    assert _names(folder)[0] == [("Old clinic",)] and _names(folder)[1] >= "0004"
    assert len(list((folder / "backups").glob("*before-update.zip"))) == 1
    run("-m", "app.manage", "migrate")
    assert len(list((folder / "backups").glob("*before-update.zip"))) == 1  # nothing to update, so no new copy
    r = run("-m", "app.manage", "downgrade", "0003")
    assert r.returncode == 0, r.stderr
    assert _names(folder) == ([("Old clinic",)], "0003")


def test_a_failed_update_puts_the_database_back(old_database):
    folder, run = old_database
    r = run("-c", "from app import manage\nreal = manage.migrate\ndef broken():\n    real()\n    raise RuntimeError('x')\nmanage.migrate = broken\nmanage.update()")
    assert r.returncode == 1 and "put back exactly as it was" in r.stderr
    assert _names(folder) == ([("Old clinic",)], "0003")


def test_a_database_from_a_newer_version_is_left_alone(old_database):
    folder, run = old_database
    with closing(sqlite3.connect(folder / "gpai.db")) as db, db:
        db.execute("UPDATE alembic_version SET version_num = '9999'")
    r = run("-m", "app.manage", "migrate")
    assert r.returncode == 1 and "newer version" in r.stderr and _names(folder)[1] == "9999"
