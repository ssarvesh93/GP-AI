import re
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session

from ..ai.deidentify import scrub
from ..ai.gateway import run_task
from ..audit import record
from ..clinical import labs, pages
from ..config import feature_on, get_settings
from ..crypto import decrypt_bytes, encrypt_bytes, sha256
from ..db import new_id, utcnow
from ..models import Document, Encounter, LabResult, Patient
from ..schemas import LabResultIn, LabReview
from ..security import Current, doctor, get_db, get_or_404
from ..services import dump, open_encounter, rows, touch, workspace

router = APIRouter(tags=["labs"])
NO_VALUES = "No values were found automatically in this file. The original is kept. You can enter values yourself."
TEXT_CHARS = 60_000
# Lines that say who the patient or the referring doctor is. The AI does not need them.
_IDENTITY = re.compile(r"^\s*(?:patient|name|pt\.?|mr\.?|mrs\.?|ms\.?|master|baby|ref(?:erred|erring)?\.?\s*(?:by|dr|doctor)?|consultant|dr\.?|doctor|address|"
                       r"phone|mobile|tel|e-?mail|uhid|mrn|abha|patient id|reg(?:istration)?\.? ?(?:no|id)|bar ?code)\b.*$", re.I | re.M)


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
        note = NO_VALUES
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


@router.post("/documents/{document_id}/read")
def read_with_ai(document_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """The AI reads the report. Its values wait for the doctor like any other, and its findings are labelled as unchecked."""
    doc = get_or_404(db, Document, document_id, "Report")
    if not feature_on("report_reading"):
        raise HTTPException(409, "Reading reports with AI is switched off for now. The original is kept.")
    # Every AI request is recorded with a consultation. A report added to the profile uses the latest one.
    enc = open_encounter(db, doc.encounter_id) if doc.encounter_id else next(
        iter(rows(db, Encounter, Encounter.patient_id == doc.patient_id, order=Encounter.created_at.desc())), None)
    if not enc:
        raise HTTPException(409, "Start a consultation with this patient first. Then the AI can read this report.")
    patient, data = get_or_404(db, Patient, doc.patient_id), _original(cur, doc)
    text = labs.pdf_text(data) if doc.mime == "application/pdf" else ""
    images, extra, pages_left = [], {}, 0
    if len(text.strip()) >= 80:
        extra = {"report_text": scrub(_IDENTITY.sub("", text), patient)[:TEXT_CHARS]}
    else:
        if not get_settings().ai_read_images:
            raise HTTPException(409, "This is a photo or scan, and sending pictures to the AI is switched off. Enter the values yourself.")
        try:
            images, total = pages.pictures(data, doc.mime)
        except pages.UnreadableFile:
            raise HTTPException(422, "This file could not be opened as a picture. Check the original.") from None
        pages_left = total - len(images)
    result = run_task(db, enc, cur, "report", extra=extra, images=images)
    db.refresh(doc)
    if result.status != "ok":
        doc.analysis_status, doc.analysis_error = ("done" if doc.analysis else "failed"), result.error
        db.commit()
        raise HTTPException(502, result.error)
    out = dict(result.output)
    printed = out.pop("name_printed").lower()
    result.output = out  # the printed name is compared here and never stored
    if pages_left:
        out["to_check"] = [*out["to_check"], f"Only the first {len(images)} pages were read. {pages_left} more were not."]
    if printed.strip() and not any(part in printed for part in patient.name.lower().split() if len(part) > 2):
        out["to_check"] = ["The name printed on this document does not match this patient. Check that it belongs to them.", *out["to_check"]]
    doc.analysis = out | {"provider": result.provider, "model": result.model, "read_as": "pictures" if images else "text", "at": utcnow().isoformat()}
    doc.analysis_status, doc.analysis_error, doc.analysis_reviewed_by, doc.analysis_reviewed_at = "done", "", None, None
    doc.report_date = doc.report_date or _date(out["report_date"])
    added = _add_values(db, doc, out["values"], text)
    record(db, "document.read", user=cur.user, entity="document", entity_id=doc.id,
           detail={"read_as": doc.analysis["read_as"], "values_added": added, "findings": len(out["findings"])})
    db.commit()
    return _document(db, doc)


def _date(text: str) -> date | None:
    try:
        d = date.fromisoformat(text)
    except ValueError:
        return None
    return d if date(1990, 1, 1) <= d <= date.today() else None


def _add_values(db: Session, doc: Document, values: list[dict], text: str) -> int:
    """Adds what the text reader missed. Every one is marked uncertain, so the doctor compares it with the original one by one."""
    known = {r.analyte_key for r in rows(db, LabResult, LabResult.document_id == doc.id)}
    added, flat = 0, text.replace(",", "")
    for v in values:
        name, printed = v["name"].strip()[:120], v["value"].strip()[:60]
        key = (labs.analyte_key(name) or name.lower())[:60]
        if not name or not re.search(r"\d", printed) or key in known or (text and printed.replace(",", "") not in flat):
            continue  # already there, not a number, or not in the text at all
        known.add(key)
        number = labs.number(printed)
        db.add(LabResult(patient_id=doc.patient_id, document_id=doc.id, analyte=name, analyte_key=key, value_text=printed, value=number,
                         unit=v["unit"].strip()[:40], ref_low=v["range_from"], ref_high=v["range_to"],
                         flag=labs.flag(number, v["range_from"], v["range_to"]), report_date=doc.report_date, certainty="uncertain",
                         source_line="Read by AI"))
        added += 1
    if added:
        doc.extraction = "ai"
        if doc.extraction_note == NO_VALUES:
            doc.extraction_note = "These values were read by AI. Compare each one with the original before you confirm it."
    return added


@router.post("/documents/{document_id}/read/review")
def review_reading(document_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    """The doctor has compared the AI's reading with the original. Only then does it reach the clinical note."""
    doc = get_or_404(db, Document, document_id, "Report")
    if doc.analysis_status != "done":
        raise HTTPException(409, "The AI has not read this report yet.")
    _affects(db, doc, cur)
    doc.analysis_reviewed_by, doc.analysis_reviewed_at = cur.user.id, utcnow()
    record(db, "document.read_review", user=cur.user, entity="document", entity_id=doc.id)
    db.commit()
    return _document(db, doc)


def _original(cur: Current, doc: Document) -> bytes:
    path = get_settings().storage_dir / cur.clinic.id / doc.storage_key
    if not path.is_file():
        raise HTTPException(404, "The original file is missing from storage.")
    data = decrypt_bytes(path.read_bytes())
    if sha256(data) != doc.checksum:
        raise HTTPException(500, "The stored file failed its integrity check.")
    return data


@router.get("/documents/{document_id}/file")
def open_file(document_id: str, cur: Current = Depends(doctor), db: Session = Depends(get_db)):
    doc = get_or_404(db, Document, document_id, "Report")
    data = _original(cur, doc)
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
