"""Fictional demo data. Every person here is invented. Built through the real API, so it follows every rule."""
import logging
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update

from .db import SessionLocal, set_clinic, utcnow
from .manage import add_clinic
from .models import Encounter, Membership, Observation, Patient, User
from .security import hash_password

PASSWORD = "clinic-demo-2026"
DOCTOR, ADMIN, OTHER = "doctor@demo.gpai", "admin@demo.gpai", "doctor@second.gpai"


def _accounts() -> str:
    with SessionLocal() as db:
        first = add_clinic(db, "Demo Family Clinic", address="12 Example Road, Panaji, Goa", phone="+91 00000 00000",
                           city="Panaji", district="North Goa", state="Goa")
        for email, name, roles in ((DOCTOR, "Dr. Asha Demo", ["doctor"]), (ADMIN, "Dr. Ravi Demo", ["admin", "doctor"])):
            u = User(email=email, name=name, password_hash=hash_password(PASSWORD))
            db.add(u)
            db.flush()
            db.add(Membership(user_id=u.id, clinic_id=first.id, roles=roles, registration_no="DEMO-0000"))
        second = add_clinic(db, "Second Demo Clinic")
        u = User(email=OTHER, name="Dr. Meera Demo", password_hash=hash_password(PASSWORD))
        db.add(u)
        db.flush()
        db.add(Membership(user_id=u.id, clinic_id=second.id, roles=["doctor"]))
        db.commit()
        return first.id


def seed() -> None:
    from .main import app
    logging.getLogger("httpx2").setLevel(logging.WARNING)  # one line per request is noise here
    clinic_id = _accounts()
    api = TestClient(app, headers={"X-GPAI": "1"})

    def call(method: str, path: str, body=None):
        r = api.request(method, f"/api{path}", json=body)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {path}: {r.text}")
        return r.json()

    call("POST", "/auth/login", {"email": DOCTOR, "password": PASSWORD})

    def patient(**kw):
        return call("POST", "/patients", {"notice_acknowledged": True, **kw})["id"]

    def visit(pid, vitals, orders=(), finish=True, days_ago=0, **fields):
        eid = call("POST", "/encounters", {"patient_id": pid})["id"]
        w = call("PATCH", f"/encounters/{eid}", {"revision": 1, **fields})
        w = call("PUT", f"/encounters/{eid}/vitals", {"values": vitals})
        for o in orders:
            w = call("POST", f"/encounters/{eid}/orders", o)
        if finish:
            for a in w["alerts"]:
                if a["status"] == "active":
                    call("POST", f"/encounters/{eid}/alerts/{a['id']}/acknowledge", {"disposition": "Reviewed in clinic (demo)."})
            if orders:
                w = call("POST", f"/encounters/{eid}/medication-check")
                call("POST", f"/encounters/{eid}/medication-check/{w['medication_check']['id']}/review", {"decision_note": "Reviewed (demo)."})
            call("POST", f"/encounters/{eid}/review")
            for kind in ("soap", "instructions"):
                call("POST", f"/encounters/{eid}/notes/{kind}/approve")
            call("POST", f"/encounters/{eid}/finalize")
        if days_ago:
            with SessionLocal() as db:
                set_clinic(db, clinic_id)
                at = utcnow() - timedelta(days=days_ago)
                db.execute(update(Encounter).where(Encounter.id == eid).values(created_at=at, finalized_at=at if finish else None))
                db.execute(update(Observation).where(Observation.encounter_id == eid).values(created_at=at, measured_at=at))
                db.execute(update(Patient).where(Patient.id == pid).values(created_at=at - timedelta(minutes=10)))
                db.commit()
        return eid

    soon = lambda n: (utcnow() + timedelta(days=n)).date().isoformat()  # noqa: E731

    # The worked example in SRS section 1: fever and cough, with vitals still to be entered.
    ramesh = patient(name="Ramesh Naik", locality="Ribandar", city="Panaji", district="North Goa", state="Goa", age_years=45, sex="male", phone="+91 90000 00001", allergy_status="recorded",
                     contact_permissions={"sms": True}, preferred_channel="sms", social_history="Drives a delivery van.")
    call("POST", f"/patients/{ramesh}/allergies", {"substance": "Penicillin", "reaction": "Rash", "severity": "moderate"})
    call("POST", f"/patients/{ramesh}/conditions", {"name": "Type 2 diabetes", "onset": "2021"})
    call("POST", f"/patients/{ramesh}/medications", {"drug": "Metformin", "strength": "500 mg", "dose": "1 tablet", "route": "Oral",
                                                     "frequency": "Twice daily", "status": "current"})
    visit(ramesh, {"systolic": 134, "diastolic": 84, "pulse": 78, "temperature": 36.8, "resp_rate": 14, "spo2": 98}, days_ago=92,
          complaint="Diabetes review", duration_value=3, duration_unit="months", history="Feels well. Takes metformin regularly. No low sugar episodes.",
          examination="Foot examination normal.", assessment="Type 2 diabetes, stable",
          plan="Continue metformin. Walk for 30 minutes daily.", investigations_ordered="HbA1c", follow_up_date=soon(3))
    visit(ramesh, {}, finish=False, complaint="Fever and cough", duration_value=5, duration_unit="days",
          history="Productive cough. Reports breathlessness on climbing stairs. No chest pain.", examination="Crackles heard at the right base.")

    sunita = patient(name="Sunita Kamat", locality="Miramar", city="Panaji", district="North Goa", state="Goa", birth_date="1962-04-18", sex="female", phone="+91 90000 00002", email="sunita@example.com",
                     contact_permissions={"email": True}, preferred_channel="email", allergy_status="none_known")
    call("POST", f"/patients/{sunita}/conditions", {"name": "Hypertension", "onset": "2015"})
    for drug, strength in (("Telmisartan", "40 mg"), ("Atorvastatin", "10 mg")):
        call("POST", f"/patients/{sunita}/medications", {"drug": drug, "strength": strength, "dose": "1 tablet", "route": "Oral",
                                                         "frequency": "Once daily", "status": "current"})
    visit(sunita, {"systolic": 148, "diastolic": 92, "pulse": 76, "temperature": 36.6, "resp_rate": 14, "spo2": 98}, days_ago=26,
          complaint="Blood pressure review", duration_value=2, duration_unit="months", history="No headache or dizziness. Missed some doses.",
          examination="Heart sounds normal. No ankle swelling.", assessment="Hypertension, above target",
          plan="Take medicines every day. Reduce salt. Keep a home blood pressure diary.", investigations_ordered="Creatinine, potassium",
          follow_up_date=soon(1))

    imran = patient(name="Imran Shaikh", locality="Fatorda", city="Margao", district="South Goa", state="Goa", birth_date="1998-09-02", sex="male", phone="+91 90000 00003")
    visit(imran, {"systolic": 118, "diastolic": 76, "pulse": 92, "temperature": 37.4, "resp_rate": 16, "spo2": 99}, days_ago=6,
          complaint="Loose motions", duration_value=2, duration_unit="days", history="Four loose motions a day. No blood. Drinking fluids.",
          examination="Abdomen soft. Not dehydrated.", assessment="Acute gastroenteritis, mild", plan="Oral rehydration. Light meals.",
          orders=[{"drug": "ORS sachet", "strength": "21 g", "dose": "1 sachet in 1 litre", "route": "Oral", "frequency": "Sip through the day", "duration": "2 days"}])
    patient(name="Lakshmi Rao", locality="Porvorim", city="Porvorim", district="North Goa", state="Goa", age_years=71, sex="female", phone="+91 90000 00004")
    api.close()
    print(f"\nDemo accounts (fictional data only). Password for all: {PASSWORD}\n  Doctor                  {DOCTOR}\n"
          f"  Administrator + doctor  {ADMIN}\n  Second clinic           {OTHER}\n")
