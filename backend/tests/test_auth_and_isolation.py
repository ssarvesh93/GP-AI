import pyotp
import pytest
from sqlalchemy import select, text, update

from app.audit import verify
from app.config import get_settings
from app.db import ClinicIsolationError, SessionLocal, engine, set_clinic, utcnow
from app.models import AuditEvent, Encounter, LoginSession, Patient, User

from .conftest import PASSWORD, Api


def test_wrong_password_locks_after_five(people, boss):
    boss("POST", "/admin/users", {"email": "lock@a.test", "name": "Lock Me", "roles": ["doctor"]})
    link = boss("POST", f"/admin/users/{next(u['id'] for u in boss('GET', '/admin/users') if u['email'] == 'lock@a.test')}/reset-link")["link"]
    token = link.split("#")[1]
    anon = boss.http.__class__(boss.http.app, headers={"X-GPAI": "1"})
    assert anon.post("/api/auth/set-password", json={"token": token, "password": "short"}).status_code == 422
    assert anon.post("/api/auth/set-password", json={"token": token, "password": PASSWORD}).status_code == 200
    assert anon.post("/api/auth/set-password", json={"token": token, "password": PASSWORD}).status_code == 400  # single use
    bad = {"email": "lock@a.test", "password": "nope"}
    assert [anon.post("/api/auth/login", json=bad).status_code for _ in range(6)] == [401] * 5 + [429]
    assert anon.post("/api/auth/login", json=bad | {"password": PASSWORD}).status_code == 429


def test_mfa_required_code_and_no_reuse(people):
    api = Api("technical@b.test")
    secret = api("POST", "/auth/mfa/setup")["secret"]
    code = pyotp.TOTP(secret).now()
    api("POST", "/auth/mfa/enable", {"code": code})
    login = {"email": "technical@b.test", "password": PASSWORD}
    assert api.http.post("/api/auth/login", json=login).json() == {"step": "mfa"}
    assert api.http.post("/api/auth/login", json=login | {"code": code}).status_code == 401  # already used
    later = pyotp.TOTP(secret).at(int(utcnow().timestamp()) + 30)
    assert api.http.post("/api/auth/login", json=login | {"code": later}).json() == {"step": "done"}


def test_mfa_setup_enforced_when_required(doc, monkeypatch):
    monkeypatch.setattr(get_settings(), "require_mfa", True)
    doc("GET", "/patients", status=403)
    assert doc("GET", "/auth/me")["mfa_setup_required"]


def test_logout_expiry_and_revocation(people):
    api = Api("doctor@a.test")
    token = api.http.cookies["gpai_session"]
    api("POST", "/auth/logout")
    api.http.cookies.set("gpai_session", token)
    api("GET", "/auth/me", status=401)
    idle = Api("doctor@a.test")
    with SessionLocal() as db:
        s = db.scalar(select(LoginSession).order_by(LoginSession.created_at.desc()))
        s.last_seen = s.last_seen.replace(year=2020)
        db.commit()
    idle("GET", "/auth/me", status=401)


def test_requests_without_header_are_blocked(doc):
    r = doc.http.post("/api/patients", json={"name": "X"}, headers={"X-GPAI": ""})
    assert r.status_code == 403


@pytest.mark.parametrize("method,path", [("GET", "/patients"), ("GET", "/dashboard"), ("POST", "/patients")])
def test_admin_and_technical_cannot_reach_clinical_data(people, method, path):
    for who in ("admin@a.test", "technical@a.test"):
        Api(who)(method, path, {"name": "X"} if method == "POST" else None, status=403)


def test_doctor_cannot_administer(doc):
    for path in ("/admin/users", "/admin/audit", "/admin/clinic", "/admin/system"):
        doc("GET", path, status=403)


def test_other_clinic_sees_nothing(doc, other, visit):
    pid, eid = visit(phone="+91 98765 43210")
    for path in (f"/patients/{pid}", f"/patients/{pid}/export", f"/encounters/{eid}", f"/encounters/{eid}/versions"):
        other("GET", path, status=404)
    other("POST", "/encounters", {"patient_id": pid}, status=404)
    other("PATCH", f"/encounters/{eid}", {"revision": 2, "plan": "x"}, status=404)
    assert other("GET", "/patients?q=9876543210") == []
    assert any(p["id"] == pid for p in doc("GET", "/patients?q=98765 43210"))


def test_data_layer_filter_and_write_guard(people, visit, db_a):
    pid, eid = visit()
    assert db_a.scalar(select(Patient).where(Patient.id == pid))
    with SessionLocal() as db:
        assert db.scalars(select(Patient)).all() == []  # no active clinic: fail closed
        set_clinic(db, people["clinic_b"])
        assert db.scalar(select(Encounter).where(Encounter.id == eid)) is None
        assert db.execute(update(Patient).where(Patient.id == pid).values(name="Stolen")).rowcount == 0
        db.add(Patient(clinic_id=people["clinic_a"], local_id="X", name="X", created_by=people["doctor_b"]))
        with pytest.raises(ClinicIsolationError):
            db.flush()


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="needs PostgreSQL")
def test_row_level_security_without_the_orm(people, visit):
    pid, _ = visit()
    with engine.begin() as c:
        count = lambda: c.execute(text("SELECT count(*) FROM patients WHERE id = :i"), {"i": pid}).scalar()  # noqa: E731
        assert count() == 0
        c.execute(text("SELECT set_config('app.clinic_id', :c, true)"), {"c": people["clinic_b"]})
        assert count() == 0
        c.execute(text("SELECT set_config('app.clinic_id', :c, true)"), {"c": people["clinic_a"]})
        assert count() == 1
        assert c.execute(text("UPDATE audit_events SET action = 'x'")).rowcount == 0
        assert c.execute(text("DELETE FROM audit_events")).rowcount == 0


def test_contact_details_are_encrypted_at_rest(visit, people):
    pid, _ = visit(phone="+91 98765 11111", abha_id="12-3456-7890-1234")
    with engine.begin() as c:
        if engine.dialect.name == "postgresql":
            c.execute(text("SELECT set_config('app.clinic_id', :c, true)"), {"c": people["clinic_a"]})
        phone, abha = c.execute(text("SELECT phone, abha_id FROM patients WHERE id = :i"), {"i": pid}).one()
    assert phone.startswith("f1:") and "98765" not in phone and "3456" not in abha


def test_audit_chain_detects_tampering(boss, visit, people):
    visit()
    assert boss("GET", "/admin/audit/verify")["intact"]
    events = boss("GET", "/admin/audit?action=patient")
    assert events and all("Test Person" not in str(e) for e in events)
    if engine.dialect.name == "sqlite":
        with SessionLocal() as db:
            e = db.scalars(select(AuditEvent).where(AuditEvent.chain == people["clinic_a"]).order_by(AuditEvent.seq)).all()[1]
            before, e.action = e.action, "changed"
            db.flush()
            assert verify(db, people["clinic_a"]) == {"intact": False, "events": 1, "first_problem": 2}
            db.rollback()


def test_disabled_user_is_signed_out(boss, people):
    api = Api("technical@a.test")
    boss("PATCH", f"/admin/users/{people['technical_a']}", {"active": False})
    api("GET", "/auth/me", status=401)
    boss("PATCH", f"/admin/users/{people['technical_a']}", {"active": True})
    boss("PATCH", f"/admin/users/{people['admin_a']}", {"active": False}, status=409)


def test_suspension_keeps_records_readable(boss, doc, visit):
    pid, eid = visit()
    boss("PATCH", "/admin/subscription", {"status": "suspended"})
    try:
        doc("GET", f"/patients/{pid}")
        doc("PATCH", f"/encounters/{eid}", {"revision": 2, "plan": "Finish what was started"})
        doc("GET", f"/patients/{pid}/export")
        doc("POST", "/encounters", {"patient_id": pid}, status=403)
        doc("POST", "/patients", {"name": "New"}, status=403)
    finally:
        boss("PATCH", "/admin/subscription", {"status": "active"})
