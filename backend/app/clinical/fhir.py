"""Maps a patient record to HL7 FHIR R4 resources for export.

Structure only. Terminology codes, ABDM profiles and the final FHIR version are open decisions (SRS TBD-09).
"""
from sqlalchemy.orm import Session

from ..models import (Allergy, ClinicalNote, Condition, ConversationSummary, Document, Encounter, LabResult, Medication, MedicationOrder,
                      Observation, Patient)
from ..services import rows
from .conversation import transcript

LOINC = {"systolic": "8480-6", "diastolic": "8462-4", "pulse": "8867-4", "temperature": "8310-5", "resp_rate": "9279-1",
         "spo2": "59408-5", "weight": "29463-7", "glucose": "2339-0"}
ENCOUNTER_STATUS = {"draft": "in-progress", "under_review": "in-progress", "finalized": "finished"}


def _verification(v: str) -> dict:
    return {"coding": [{"code": "confirmed" if v == "confirmed" else "unconfirmed"}]}


def patient_bundle(db: Session, p: Patient) -> dict:
    of = lambda m: rows(db, m, m.patient_id == p.id)  # noqa: E731
    subject = {"reference": f"Patient/{p.id}"}
    telecom = [{"system": s, "value": v} for s, v in (("phone", p.phone), ("email", p.email)) if v]
    ids = [{"system": "urn:gp-ai:local-id", "value": p.local_id}]
    if p.abha_id:
        ids.append({"system": "urn:gp-ai:abha", "value": p.abha_id, "assigner": {"display": p.abha_status}})
    out = [{"resourceType": "Patient", "id": p.id, "identifier": ids, "name": [{"text": p.name}], "gender": p.sex,
            "telecom": telecom, **({"birthDate": p.birth_date.isoformat()} if p.birth_date else {}),
            **({"address": [{"text": p.address}]} if p.address else {})}]
    encounters = of(Encounter)
    for e in encounters:
        ref = {"reference": f"Encounter/{e.id}"}
        out.append({"resourceType": "Encounter", "id": e.id, "status": ENCOUNTER_STATUS[e.status], "class": {"code": "AMB"},
                    "subject": subject, "period": {"start": e.created_at.isoformat()}, "reasonCode": [{"text": e.complaint}]})
        for o in rows(db, MedicationOrder, MedicationOrder.encounter_id == e.id):
            out.append({"resourceType": "MedicationRequest", "id": o.id, "status": "active" if e.status == "finalized" else "draft",
                        "intent": "order", "subject": subject, "encounter": ref,
                        "medicationCodeableConcept": {"text": f"{o.drug} {o.strength}".strip()},
                        "dosageInstruction": [{"text": ", ".join(x for x in (o.dose, o.route, o.frequency, o.duration, o.instructions) if x)}]})
        for n in rows(db, ClinicalNote, ClinicalNote.encounter_id == e.id, ClinicalNote.status == "approved"):
            out.append({"resourceType": "Composition", "id": n.id, "status": "final", "type": {"text": n.kind}, "subject": subject,
                        "encounter": ref, "date": n.approved_at.isoformat(), "title": n.kind,
                        "section": [{"title": k, "text": {"status": "generated", "div": v}} for k, v in n.content.items()]})
        if said := transcript(db, e.id):
            out.append({"resourceType": "Communication", "id": f"transcript-{e.id}", "status": "completed", "subject": subject, "encounter": ref,
                        "category": [{"text": "Consultation transcript, made by speech recognition"}], "payload": [{"contentString": said}]})
        for s in rows(db, ConversationSummary, ConversationSummary.encounter_id == e.id, ConversationSummary.status != "replaced"):
            out.append({"resourceType": "Composition", "id": s.id, "status": "final" if s.status == "approved" else "preliminary",
                        "type": {"text": "conversation_summary"}, "subject": subject, "encounter": ref, "date": s.created_at.isoformat(),
                        "title": "Conversation summary",
                        "section": [{"title": k, "text": {"status": "generated", "div": v}} for k, v in s.content.items()]})
    for o in of(Observation):
        if o.replaced_at is None:
            out.append({"resourceType": "Observation", "id": o.id, "status": "preliminary" if o.verification == "heard" else "final",
                        "code": {"coding": [{"system": "http://loinc.org", "code": LOINC[o.type]}], "text": o.type}, "subject": subject,
                        "encounter": {"reference": f"Encounter/{o.encounter_id}"}, "effectiveDateTime": o.measured_at.isoformat(),
                        "valueQuantity": {"value": o.value, "unit": o.unit}})
    for r in of(LabResult):
        if r.status == "confirmed":
            limits = {k: {"value": v} for k, v in (("low", r.ref_low), ("high", r.ref_high)) if v is not None}
            value = {"valueQuantity": {"value": r.value, "unit": r.unit}} if r.value is not None else {"valueString": f"{r.value_text} {r.unit}".strip()}
            out.append({"resourceType": "Observation", "id": r.id, "status": "final", "code": {"text": r.analyte}, "subject": subject,
                        "derivedFrom": [{"reference": f"DocumentReference/{r.document_id}"}], **value,
                        **({"referenceRange": [limits]} if limits else {}),
                        **({"effectiveDateTime": r.report_date.isoformat()} if r.report_date else {})})
    for c in of(Condition):
        out.append({"resourceType": "Condition", "id": c.id, "subject": subject, "code": {"text": c.name},
                    "clinicalStatus": {"coding": [{"code": "active" if c.status == "active" else "inactive"}]},
                    "verificationStatus": {"coding": [{"code": "entered-in-error"}]} if c.status == "entered_in_error" else _verification(c.verification)})
    for a in of(Allergy):
        out.append({"resourceType": "AllergyIntolerance", "id": a.id, "patient": subject, "code": {"text": a.substance},
                    "verificationStatus": {"coding": [{"code": "entered-in-error"}]} if a.status == "entered_in_error" else _verification(a.verification),
                    "reaction": [{"manifestation": [{"text": a.reaction or "Not recorded"}]}]})
    for m in of(Medication):
        out.append({"resourceType": "MedicationStatement", "id": m.id, "subject": subject,
                    "status": {"current": "active", "historical": "completed", "discontinued": "stopped",
                               "entered_in_error": "entered-in-error"}.get(m.status, "unknown"),
                    "medicationCodeableConcept": {"text": f"{m.drug} {m.strength}".strip()}})
    for d in of(Document):
        out.append({"resourceType": "DocumentReference", "id": d.id, "status": "current", "subject": subject,
                    "content": [{"attachment": {"contentType": d.mime, "title": d.filename, "size": d.size}}]})
    return {"resourceType": "Bundle", "type": "collection", "entry": [{"resource": r} for r in out]}
