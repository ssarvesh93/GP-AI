"""Tests run on a temporary database. Set TEST_DATABASE_URL to run the same suite on PostgreSQL."""
import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp(prefix="gpai-test-"))
os.environ.update(DATABASE_URL=os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(_tmp / 'test.db').as_posix()}",
                  STORAGE_DIR=str(_tmp / "storage"), ENVIRONMENT="development", REQUIRE_MFA="false", AI_PROVIDER="builtin",
                  MESSAGING_MODE="simulate", DRUG_DATA_SOURCE="demo", ENCRYPTION_KEYS="test-secret")

import pytest
from fastapi.testclient import TestClient

from app import credit
from app.db import SessionLocal, set_clinic
from app.main import app
from app.manage import add_clinic, migrate
from app.models import Membership, User
from app.security import hash_password

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session")
def people():
    migrate()
    with SessionLocal() as db:
        out = {}
        for tag in ("a", "b"):
            clinic = add_clinic(db, f"Clinic {tag.upper()}")
            out[f"clinic_{tag}"] = clinic.id
            for role in ("doctor", "admin", "technical"):
                u = User(email=f"{role}@{tag}.test", name=f"{role.title()} {tag.upper()}", password_hash=hash_password(PASSWORD))
                db.add(u)
                db.flush()
                db.add(Membership(user_id=u.id, clinic_id=clinic.id, roles=[role]))
                out[f"{role}_{tag}"] = u.id
            db.flush()
        db.commit()
    return out


class Api:
    def __init__(self, email):
        self.http = TestClient(app, headers={"X-GPAI": "1"}, raise_server_exceptions=False)
        r = self.http.post("/api/auth/login", json={"email": email, "password": PASSWORD})
        assert r.json() == {"step": "done"}, r.text

    def __call__(self, method, path, body=None, status=None, **kw):
        r = self.http.request(method, f"/api{path}", json=body, **kw)
        if status:
            assert r.status_code == status, f"{r.status_code} {r.text}"
        else:
            assert r.status_code < 400, f"{r.status_code} {r.text}"
        return r.json() if "json" in r.headers.get("content-type", "") else r


@pytest.fixture
def doc(people):
    return Api("doctor@a.test")


@pytest.fixture
def other(people):
    return Api("doctor@b.test")


@pytest.fixture
def boss(people):
    return Api("admin@a.test")


@pytest.fixture
def db_a(people):
    with SessionLocal() as db:
        set_clinic(db, people["clinic_a"])
        yield db


@pytest.fixture
def visit(doc):
    """Start a consultation; returns (patient id, consultation id)."""
    def make(complaint="Fever and cough", history="", age=45, days=5, **patient):
        p = doc("POST", "/patients", {"name": "Test Person", "age_years": age, "sex": "male", **patient})
        e = doc("POST", "/encounters", {"patient_id": p["id"]})["id"]
        doc("PATCH", f"/encounters/{e}", {"revision": 1, "complaint": complaint, "duration_value": days, "duration_unit": "days", "history": history})
        return p["id"], e
    return make


@pytest.fixture(autouse=True)
def fresh_credit():
    credit._used_up.clear()
    yield
    credit._used_up.clear()
