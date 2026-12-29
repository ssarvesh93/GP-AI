"""Doctors opening their own account, and what an administrator records about them."""
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app

FORM = {"name": "Dr Asha Rao", "email": "asha@new.test", "password": "a long enough phrase", "phone": "+91 98765 43210", "qualification": "MBBS, MD",
        "specialty": "General medicine", "council": "Goa Medical Council", "registration_no": "GMC-1", "clinic_name": "Rao Clinic", "declaration": True}


def client():
    return TestClient(app, headers={"X-GPAI": "1"}, raise_server_exceptions=False)


def test_doctor_registers_and_gets_an_empty_clinic(people, visit):
    pid, _ = visit()
    c = client()
    assert c.get("/api/auth/registration").json() == {"open": True}
    assert c.post("/api/auth/register", json=FORM).status_code == 201
    me = c.get("/api/auth/me").json()
    assert me["clinic"]["name"] == "Rao Clinic" and set(me["user"]["roles"] if "roles" in me["user"] else me["roles"]) == {"admin", "doctor"}
    assert me["registration"] == {"number": "GMC-1", "verified": False, "council": "Goa Medical Council", "qualification": "MBBS, MD",
                                  "specialty": "General medicine"}
    assert c.get("/api/patients").json() == [] and c.get(f"/api/patients/{pid}").status_code == 404
    assert c.post("/api/patients", json={"name": "First Patient", "age_years": 30, "sex": "female"}).status_code == 201
    assert client().post("/api/auth/login", json={"email": "asha@new.test", "password": FORM["password"]}).json() == {"step": "done"}


def test_registration_is_refused_when_wrong_or_closed(people, monkeypatch):
    def send(**change):
        return client().post("/api/auth/register", json=FORM | {"email": "x@new.test"} | change)
    assert send(email="doctor@a.test").status_code == 409
    assert send(declaration=False).status_code == 422 and send(registration_no=" ").status_code == 422 and send(password="short").status_code == 422
    monkeypatch.setattr(get_settings(), "open_registration", False)
    assert send().status_code == 403 and client().get("/api/auth/registration").json() == {"open": False}


def test_nobody_confirms_their_own_registration(people):
    c = client()
    assert c.post("/api/auth/register", json=FORM | {"email": "self@new.test"}).status_code == 201
    me = next(u for u in c.get("/api/admin/users").json() if u["email"] == "self@new.test")
    assert c.patch(f"/api/admin/users/{me['id']}", json={"registration_verified": True}).status_code == 409


def test_admin_registers_a_doctor(boss):
    boss("POST", "/admin/users", {"name": "Dr New", "email": "new@a.test", "roles": ["doctor"], "registration_no": "R-9", "council": "Goa Medical Council",
                                  "qualification": "MBBS", "specialty": "Paediatrics"})
    u = next(u for u in boss("GET", "/admin/users") if u["email"] == "new@a.test")
    assert (u["council"], u["qualification"], u["specialty"]) == ("Goa Medical Council", "MBBS", "Paediatrics")


def test_sign_in_cookie_is_https_only_when_opened_over_https(people):
    body = {"email": "doctor@a.test", "password": "correct horse battery"}
    for origin, secure in (("https://x.trycloudflare.com", True), ("http://localhost:3000", False)):
        r = client().post("/api/auth/login", json=body, headers={"Origin": origin})
        assert r.json() == {"step": "done"} and ("secure" in r.headers["set-cookie"].lower()) is secure
