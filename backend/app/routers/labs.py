from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session

from ..audit import record
from ..clinical import labs
from ..config import get_settings
from ..crypto import decrypt_bytes, encrypt_bytes, sha256
from ..db import new_id, utcnow
from ..models import Document, Encounter, LabResult, Patient
from ..schemas import LabResultIn, LabReview
from ..security import Current, doctor, get_db, get_or_404
from ..services import dump, open_encounter, rows, touch, workspace

router = APIRouter(tags=["labs"])


def _affects(db: Session, doc: Document, cur: Current) -> None:
    """A reviewed result belongs in the note, so the consultation must still be open."""
    if doc.encounter_id:
        touch(db, open_encounter(db, doc.encounter_id), cur)


def _document(db: Session, doc: Document) -> dict:
    return dump(doc, "storage_key", "checksum") | {
        "labs": [dump(r) for r in rows(db, LabResult, LabResult.document_id == doc.id)]}


def _store(db: Session, cur: Current, patient: Patient, enc: Encounter | None, file: UploadFile) -> Document:
    limit = get_settings().max_upload_mb
    data = file.file.read(limit * 1024 * 1024 + 1)
    if len(data) > limit * 1024 * 1024:
        raise HTTPException(413, f"The file is larger than {limit} MB.")
    mime = labs.sniff(data)
    if not mime:
        raise HTTPException(415, "Upload a PDF, JPG or PNG file.")
    checksum = sha256(data)
    if rows(db, Document, Document.patient_id == patient.id, Document.checksum == checksum):
        raise HTTPException(409, "This report has already been added for this patient.")

    text = labs.pdf_text(data) if mime == "application/pdf" else ""
    found = labs.parse(text)
    note = ""
    if not found:
        note = ("Values could not be read from this file. The original is kept. Open it and enter the values yourself."
                if mime == "application/pdf" else "Photos are not read automatically. The original is kept. Enter the values yourself.")
    elif not any(part.lower() in text.lower() for part in patient.name.split() if len(part) > 2):
        note = "The patient's name was not found in this report. Check that it belongs to this patient."
    key = new_id()
    folder = get_settings().storage_dir / cur.clinic.id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / key).write_bytes(encrypt_bytes(data))
    name = (file.filename or "report").replace("\\", "/").split("/")[-1]
    name = "".join(c for c in name if c.isprintable() and c not in '"<>|:*?')[:200] or "report"
    doc = Document(patient_id=patient.id, encounter_id=enc.id if enc else None, filename=name, mime=mime, size=len(data),
                   checksum=checksum, storage_key=key, extraction="extracted" if found else "manual_review", extraction_note=note,
                   report_date=labs.report_date(text), uploaded_by=cur.user.id)
    db.add(doc)
    db.flush()
    for r in found:
        db.add(LabResult(patient_id=patient.id, document_id=doc.id, report_date=doc.report_date, **r))
    record(db, "document.upload", user=cur.user, entity="document", entity_id=doc.id,
           detail={"type": mime, "values_found": len(found)})
    return doc


@router.post("/encounters/{encounter_id}/documents")
def upload_to_encounter(encounter_id: str, file: UploadFile = File(), cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    enc = open_encounter(db, encounter_id)
    _store(db, cur, get_or_404(db, Patient, enc.patient_id), enc, file)
    out = workspace(db, enc)
    db.commit()
    return out


@router.post("/patients/{patient_id}/documents", status_code=201)
def upload_to_patient(patient_id: str, file: UploadFile = File(), cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    doc = _store(db, cur, get_or_404(db, Patient, patient_id, "Patient"), None, file)
    db.commit()
    return _document(db, doc)


@router.get("/documents/{document_id}/file")
def open_file(document_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    doc = get_or_404(db, Document, document_id, "Report")
    path = get_settings().storage_dir / cur.clinic.id / doc.storage_key
    if not path.is_file():
        raise HTTPException(404, "The original file is missing from storage.")
    data = decrypt_bytes(path.read_bytes())
    if sha256(data) != doc.checksum:
        raise HTTPException(500, "The stored file failed its integrity check.")
    record(db, "document.view", user=cur.user, entity="document", entity_id=doc.id)
    db.commit()
    ext = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}[doc.mime]
    return Response(data, media_type=doc.mime, headers={"Content-Disposition": f'inline; filename="report.{ext}"'})


@router.post("/documents/{document_id}/results")
def add_result(document_id: str, body: LabResultIn, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """A value the doctor reads from the original report and types in."""
    doc = get_or_404(db, Document, document_id, "Report")
    _affects(db, doc, cur)
    row = LabResult(patient_id=doc.patient_id, document_id=doc.id, certainty="manual", status="confirmed", reviewed_by=cur.user.id,
                    reviewed_at=utcnow(), analyte=body.analyte, analyte_key=body.analyte.lower()[:60], value_text=body.value_text)
    _fill(row, body)
    db.add(row)
    db.flush()
    record(db, "lab.manual_entry", user=cur.user, entity="lab_result", entity_id=row.id)
    db.commit()
    return _document(db, doc)


def _fill(row: LabResult, body: LabResultIn) -> None:
    row.analyte, row.value_text, row.unit = body.analyte, body.value_text, body.unit
    row.analyte_key = labs.analyte_key(body.analyte) or body.analyte.lower()[:60]
    row.value = labs.number(body.value_text)
    row.ref_low, row.ref_high, row.report_date = body.ref_low, body.ref_high, body.report_date
    row.flag = labs.flag(row.value, row.ref_low, row.ref_high)


@router.put("/lab-results/{result_id}")
def review_result(result_id: str, body: LabReview, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    row = get_or_404(db, LabResult, result_id, "Result")
    doc = get_or_404(db, Document, row.document_id, "Report")
    _affects(db, doc, cur)
    keys = ("analyte", "value_text", "unit", "ref_low", "ref_high", "report_date")
    before = {k: getattr(row, k) for k in keys}
    changed = [k for k in keys if before[k] != getattr(body, k)]
    if changed:
        row.original = row.original or before  # what the report said, kept after a correction
        _fill(row, body)
    row.status, row.reviewed_by, row.reviewed_at = body.status, cur.user.id, utcnow()
    record(db, f"lab.{body.status}", user=cur.user, entity="lab_result", entity_id=row.id, detail={"corrected": changed})
    db.commit()
    return _document(db, doc)
