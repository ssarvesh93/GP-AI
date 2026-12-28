from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from ..audit import record
from ..clinical.fhir import patient_bundle
from ..crypto import lookup_hash
from ..db import utcnow
from ..models import (Allergy, Clinic, Condition, Document, Encounter, LabResult, Medication, Message, Patient,
                      PrivacyRecord)
from ..schemas import AllergyIn, ConditionIn, MedicationIn, PatientCreate, PatientIn
from ..security import Current, active_doctor, doctor, get_db, get_or_404
from ..services import dump, names, patient_age, patient_out, rows

router = APIRouter(prefix="/patients", tags=["patients"])


def phone_key(phone: str) -> str | None:
    digits = "".join(c for c in phone if c.isdigit())
    return lookup_hash(digits[-10:]) if len(digits) >= 7 else None


def _apply(p: Patient, body: PatientIn) -> list[str]:
    changed = [k for k, v in body.model_dump(exclude={"notice_acknowledged"}).items() if (getattr(p, k) or "") != (v or "")]
    if body.abha_id != (p.abha_id or ""):
        p.abha_status = "entered_not_verified" if body.abha_id else "not_provided"
        p.abha_hash = lookup_hash(body.abha_id.lower()) if body.abha_id else None
    if body.age_years != p.age_years:
        p.age_recorded_on = date.today() if body.age_years is not None else None
    for k, v in body.model_dump(exclude={"notice_acknowledged"}).items():
        setattr(p, k, v)
    p.phone_hash = phone_key(body.phone)
    return changed


def _summary(p: Patient) -> dict:
    return {"id": p.id, "local_id": p.local_id, "name": p.name, "age": patient_age(p), "sex": p.sex, "phone": p.phone or "",
            "abha_status": p.abha_status}


@router.get("")
def search(q: str = Query("", max_length=100), cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    q = q.strip()
    stmt = select(Patient)
    if q:
        safe = q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        match = [func.lower(Patient.name).like(f"%{safe}%", escape="\\"),
                 func.lower(Patient.local_id).like(f"%{safe}%", escape="\\"),
                 Patient.abha_hash == lookup_hash(q.lower().replace(" ", "").replace("-", "") if "@" not in q else q.lower())]
        if key := phone_key(q):
            match.append(Patient.phone_hash == key)
        stmt = stmt.where(or_(*match)).order_by(Patient.name)
    else:
        stmt = stmt.order_by(Patient.created_at.desc())
    found = db.scalars(stmt.limit(50)).all()
    if q:
        record(db, "patient.search", user=cur.user, detail={"results": len(found)})
        db.commit()
    return [_summary(p) for p in found]


@router.post("/similar")
def similar(body: PatientIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """Possible existing records, for the doctor to compare. Records are never merged automatically."""
    match = [func.lower(Patient.name) == body.name.lower()]
    if key := phone_key(body.phone):
        match.append(Patient.phone_hash == key)
    return [_summary(p) for p in db.scalars(select(Patient).where(or_(*match)).limit(5))]


@router.post("", status_code=201)
def register(body: PatientCreate, cur: Current = Depends(active_doctor), db: Session = Depends(get_db)):
    db.execute(update(Clinic).where(Clinic.id == cur.clinic.id).values(next_patient_no=Clinic.next_patient_no + 1)
               .execution_options(synchronize_session=False))
    number = db.scalar(select(Clinic.next_patient_no).where(Clinic.id == cur.clinic.id)) - 1
    p = Patient(local_id=f"GP-{number:06d}", name=body.name, created_by=cur.user.id)
    _apply(p, body)
    db.add(p)
    db.flush()
    db.add(PrivacyRecord(patient_id=p.id, kind="clinic_notice", notice_version=cur.clinic.privacy_notice_version,
                         status="acknowledged" if body.notice_acknowledged else "not_given", recorded_by=cur.user.id))
    _record_permissions(db, cur, p, {})
    record(db, "patient.create", user=cur.user, entity="patient", entity_id=p.id)
    db.commit()
    return patient_out(p)


def _record_permissions(db, cur, p, before: dict):
    for channel, allowed in (p.contact_permissions or {}).items():
        if allowed != before.get(channel, False):
            db.add(PrivacyRecord(patient_id=p.id, kind="communication_permission", detail=channel,
                                 notice_version=cur.clinic.privacy_notice_version,
                                 status="granted" if allowed else "withdrawn", recorded_by=cur.user.id))


@router.get("/{patient_id}")
def profile(patient_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    p = get_or_404(db, Patient, patient_id, "Patient")
    of = lambda m: rows(db, m, m.patient_id == p.id)  # noqa: E731
    encounters = sorted(of(Encounter), key=lambda e: e.created_at, reverse=True)
    documents = of(Document)
    who = names(db, [e.doctor_id for e in encounters])
    record(db, "patient.view", user=cur.user, entity="patient", entity_id=p.id)
    db.commit()
    return {
        "patient": patient_out(p),
        "conditions": [dump(x) for x in of(Condition)], "allergies": [dump(x) for x in of(Allergy)],
        "medications": [dump(x) for x in of(Medication)],
        "encounters": [{"id": e.id, "status": e.status, "complaint": e.complaint, "assessment": e.assessment,
                        "created_at": e.created_at, "finalized_at": e.finalized_at, "follow_up_date": e.follow_up_date,
                        "doctor_name": who.get(e.doctor_id, "")} for e in encounters],
        "documents": [dump(d, "storage_key", "checksum") for d in documents],
        "labs": [dump(r) for r in of(LabResult)],
        "privacy": [dump(r) for r in of(PrivacyRecord)],
        "timeline": _timeline(p, encounters, documents, of(Condition), of(Allergy), of(Medication), of(Message)),
    }


def _timeline(p, encounters, documents, conditions, allergies, medications, messages) -> list[dict]:
    items = [{"at": p.created_at, "kind": "registration", "title": "Patient registered", "detail": p.local_id}]
    items += [{"at": e.created_at, "kind": "encounter", "title": e.complaint or "Consultation started",
               "detail": e.assessment or "No diagnosis recorded yet", "status": e.status, "encounter_id": e.id} for e in encounters]
    items += [{"at": d.created_at, "kind": "report", "title": f"Report added: {d.filename}",
               "detail": f"Report date {d.report_date}" if d.report_date else "Report date not found",
               "document_id": d.id} for d in documents]
    for label, group, field in (("Condition", conditions, "name"), ("Allergy", allergies, "substance"), ("Medicine", medications, "drug")):
        for x in group:
            items.append({"at": x.created_at, "kind": label.lower(), "title": f"{label} recorded: {getattr(x, field)}",
                          "detail": f"{x.source}, {x.verification}"})
            if x.original:
                items.append({"at": x.updated_at, "kind": label.lower(), "title": f"{label} updated: {getattr(x, field)}",
                              "detail": f"Now {x.status.replace('_', ' ')}"})
    items += [{"at": m.created_at, "kind": "message", "title": f"Follow-up reminder by {m.channel}", "detail": m.status} for m in messages]
    return sorted(items, key=lambda i: i["at"], reverse=True)


@router.put("/{patient_id}")
def correct(patient_id: str, body: PatientIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    p = get_or_404(db, Patient, patient_id, "Patient")
    before = dict(p.contact_permissions or {})
    changed = _apply(p, body)
    _record_permissions(db, cur, p, before)
    record(db, "patient.correct", user=cur.user, entity="patient", entity_id=p.id, detail={"fields": changed})
    db.commit()
    return patient_out(p)


@router.post("/{patient_id}/privacy-notice")
def acknowledge_notice(patient_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    p = get_or_404(db, Patient, patient_id, "Patient")
    db.add(PrivacyRecord(patient_id=p.id, kind="clinic_notice", notice_version=cur.clinic.privacy_notice_version,
                         status="acknowledged", recorded_by=cur.user.id))
    record(db, "privacy.notice", user=cur.user, entity="patient", entity_id=p.id)
    db.commit()
    return {"ok": True}


@router.get("/{patient_id}/export")
def export(patient_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    p = get_or_404(db, Patient, patient_id, "Patient")
    record(db, "patient.export", user=cur.user, entity="patient", entity_id=p.id)
    db.commit()
    return patient_bundle(db, p)


def _entry_routes(path: str, model, schema, label: str):
    """Create and correct endpoints for conditions, allergies and medications."""

    @router.post(f"/{{patient_id}}/{path}", status_code=201, name=f"add_{path}")
    def add(patient_id: str, body: schema, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
        p = get_or_404(db, Patient, patient_id, "Patient")
        row = model(patient_id=p.id, **body.model_dump())
        db.add(row)
        if model is Allergy:
            p.allergy_status = "recorded"
        db.flush()
        record(db, f"{label}.create", user=cur.user, entity=label, entity_id=row.id)
        db.commit()
        return dump(row)

    @router.put(f"/{{patient_id}}/{path}/{{entry_id}}", name=f"update_{path}")
    def change(patient_id: str, entry_id: str, body: schema, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
        row = get_or_404(db, model, entry_id, label.capitalize())
        if row.patient_id != patient_id:
            raise HTTPException(404, f"{label.capitalize()} not found.")
        new = body.model_dump()
        old = {k: getattr(row, k) for k in new}
        if old != new:
            row.original = row.original or old
            for k, v in new.items():
                setattr(row, k, v)
            row.updated_at = utcnow()
        record(db, f"{label}.correct", user=cur.user, entity=label, entity_id=row.id,
               detail={"fields": [k for k in new if new[k] != old[k]]})
        db.commit()
        return dump(row)


_entry_routes("conditions", Condition, ConditionIn, "condition")
_entry_routes("allergies", Allergy, AllergyIn, "allergy")
_entry_routes("medications", Medication, MedicationIn, "medication")
