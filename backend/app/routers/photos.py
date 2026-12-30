"""The doctor's phone as the camera for a patient who is open on another device.

The computer shows a QR code. Its link lets a phone add reports to one consultation or profile for 15 minutes, without signing in, and lets it
do and see nothing else. The key holds no patient details, is encrypted, and stands after '#', so it stays out of logs.
"""
import base64
import time
from typing import Annotated
from uuid import UUID

import segno
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from pydantic import StringConstraints
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import record
from ..config import get_settings
from ..crypto import decrypt_bytes, encrypt_bytes
from ..models import Clinic, Document, Encounter, Membership, Patient, User
from ..schemas import Body
from ..security import Current, doctor, get_db, get_or_404, set_clinic
from ..services import open_encounter
from .labs import store

router = APIRouter(tags=["photos"])
MINUTES = 15
NO_ADDRESS = ("A phone cannot reach this copy of GP-AI yet. Ask the person who runs it to start it with --invite or --share, or with --lan when both devices use "
              "the same Wi-Fi. You can also open GP-AI on the phone itself.")
ENDED = "This link has ended. Choose Use my phone on the computer again and scan the new code."


class PhotoLink(Body):
    encounter_id: str = ""
    patient_id: str = ""
    origin: Annotated[str, StringConstraints(max_length=200, pattern=r"^(https?://[A-Za-z0-9.\-]+(:\d{1,5})?)?$")] = ""


def _local(address: str) -> bool:
    return not address or address.split("//")[-1].split(":")[0] in ("localhost", "127.0.0.1")


@router.post("/photo-link")
def make_link(body: PhotoLink, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    if body.encounter_id:
        enc = open_encounter(db, body.encounter_id)
        kind, target, patient = b"e", enc.id, get_or_404(db, Patient, enc.patient_id)
    else:
        patient = get_or_404(db, Patient, body.patient_id, "Patient")
        kind, target = b"p", patient.id
    address = next((a.rstrip("/") for a in (get_settings().app_url, body.origin) if not _local(a)), "")
    if not address:
        raise HTTPException(409, NO_ADDRESS)
    plain = kind + b"".join(UUID(i).bytes for i in (target, cur.clinic.id, cur.user.id)) + int(time.time() + MINUTES * 60).to_bytes(5, "big")
    link = f"{address}/photo#{base64.urlsafe_b64encode(encrypt_bytes(plain)).decode().rstrip('=')}"
    record(db, "document.photo_link", user=cur.user, entity="patient", entity_id=patient.id)
    db.commit()
    return {"link": link, "qr": segno.make(link, error="l").svg_data_uri(scale=5, border=3), "minutes": MINUTES, "patient": patient.local_id, "count": _count(db, patient.id)}


def _count(db: Session, patient_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Document).where(Document.patient_id == patient_id)) or 0


@router.get("/photo-link/{patient_id}")
def arrived(patient_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """How many reports there are now, so that the computer knows when one arrives."""
    return {"count": _count(db, get_or_404(db, Patient, patient_id, "Patient").id)}


def _opened(key: Annotated[str, Header(alias="X-Photo-Key", max_length=600)] = "", db: Session = Depends(get_db)):
    try:
        plain = decrypt_bytes(base64.urlsafe_b64decode(key + "=" * (-len(key) % 4)))
        if len(plain) != 54 or int.from_bytes(plain[49:], "big") < time.time():
            raise ValueError
        target, clinic_id, user_id = (UUID(bytes=plain[i:i + 16]).hex for i in (1, 17, 33))
    except (InvalidToken, ValueError):
        raise HTTPException(410, ENDED) from None
    member = db.scalar(select(Membership).where(Membership.user_id == user_id, Membership.clinic_id == clinic_id, Membership.active.is_(True)))
    if not member or "doctor" not in member.roles:
        raise HTTPException(410, ENDED)
    set_clinic(db, clinic_id)
    cur = Current(db.get(User, user_id), member, db.get(Clinic, clinic_id), None, "active")
    enc = open_encounter(db, target) if plain[:1] == b"e" else None
    return cur, enc, get_or_404(db, Patient, enc.patient_id if enc else target, "Patient")


@router.get("/photo")
def check_link(opened=Depends(_opened)):
    """The number on the phone must match the one on the computer. No name is shown."""
    return {"patient": opened[2].local_id, "max_mb": get_settings().max_upload_mb}


@router.post("/photo", status_code=201)
def add_photo(file: UploadFile = File(), opened=Depends(_opened), db: Session = Depends(get_db)):
    cur, enc, patient = opened
    store(db, cur, patient, enc, file)
    db.commit()
    return {"ok": True}
