"""The doctor's phone as the camera for a patient open on the computer."""
import io
import time

import pytest
from PIL import Image

from app.config import get_settings
from app.routers import photos


def picture(shade=200):
    out = io.BytesIO()
    Image.new("RGB", (60, 80), (shade,) * 3).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def phone(doc):
    """A device that is not signed in."""
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app, headers={"X-GPAI": "1"})


def send(phone, link, data=None, status=201):
    key = {"X-Photo-Key": link["link"].split("#")[1]}
    r = phone.post("/api/photo", files={"file": ("p.jpg", data or picture())}, headers=key) if data is not False else phone.get("/api/photo", headers=key)
    assert r.status_code == status, r.text
    return r.json()


def test_phone_adds_a_report(doc, visit, phone):
    p, e = visit()
    link = doc("POST", "/photo-link", {"encounter_id": e, "origin": "https://clinic.example"})
    assert link["link"].startswith("https://clinic.example/photo#") and link["qr"].startswith("data:image/svg") and link["count"] == 0
    shown = send(phone, link, False, 200)
    assert shown["patient"] == link["patient"] and "Test Person" not in str(shown)
    assert send(phone, link) == {"ok": True}
    assert doc("GET", f"/photo-link/{p}")["count"] == 1
    assert [d["encounter_id"] for d in doc("GET", f"/encounters/{e}")["documents"]] == [e]
    send(phone, link, status=409)  # the same photo twice
    send(phone, link, b"not a picture", 415)
    link = doc("POST", "/photo-link", {"patient_id": p, "origin": "https://clinic.example"})
    send(phone, link, picture(90))
    assert doc("GET", f"/photo-link/{p}")["count"] == 2


def test_the_code_opens_nothing_else_and_ends(doc, visit, phone, monkeypatch):
    _, e = visit()
    link = doc("POST", "/photo-link", {"encounter_id": e, "origin": "https://clinic.example"})
    key = link["link"].split("#")[1]
    for path in (f"/api/encounters/{e}", "/api/patients", "/api/auth/me"):
        assert phone.get(path, headers={"X-Photo-Key": key}).status_code == 401
    for bad in ("", "abc", key[:-6] + "AAAAAA", "é".encode()):
        assert phone.get("/api/photo", headers={"X-Photo-Key": bad}).status_code == 410
    later = time.time() + 16 * 60
    monkeypatch.setattr(photos.time, "time", lambda: later)
    send(phone, link, status=410)


def test_no_photo_after_review(doc, visit, phone):
    from .test_consultation import _finish
    _, e = visit()
    link = doc("POST", "/photo-link", {"encounter_id": e, "origin": "https://clinic.example"})
    _finish(doc, e)
    send(phone, link, status=409)


def test_code_only_for_the_own_clinic_and_with_an_address(doc, other, visit, monkeypatch):
    p, e = visit()
    other("POST", "/photo-link", {"encounter_id": e, "origin": "https://x.example"}, status=404)
    other("POST", "/photo-link", {"patient_id": p, "origin": "https://x.example"}, status=404)
    other("GET", f"/photo-link/{p}", status=404)
    assert "--invite" in doc("POST", "/photo-link", {"encounter_id": e, "origin": "http://localhost:3000"}, status=409)["detail"]
    doc("POST", "/photo-link", {"encounter_id": e, "origin": "javascript:alert(1)"}, status=422)
    monkeypatch.setattr(get_settings(), "app_url", "https://public.example")
    assert doc("POST", "/photo-link", {"encounter_id": e, "origin": "http://localhost:3000"})["link"].startswith("https://public.example/photo#")
