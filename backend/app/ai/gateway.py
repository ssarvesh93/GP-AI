"""The only entry point for AI calls: retrieves evidence, calls the provider, validates, and records the interaction."""
import hashlib
import json
import logging
import time

from sqlalchemy.orm import Session

from .. import speech
from ..audit import record
from ..clinical.knowledge import retrieve
from ..config import get_settings
from ..db import new_id
from ..models import (AIInteraction, Allergy, Condition, Document, Encounter, HistoryQuestion, LabResult, Medication,
                      MedicationOrder, Patient)
from ..security import Current, get_or_404
from ..services import current_vitals, patient_age, rows
from . import providers
from .deidentify import build_context, scrub
from .prompts import PROMPT_VERSION
from .schemas import CheckOutput, CommandOutput, ConversationOutput, HistoryOutput, InterviewOutput, ListenOutput, MedicinesOutput, PatientHistoryOutput, ReasoningOutput, ReportOutput

log = logging.getLogger("gpai.ai")
SCHEMAS = {"history": HistoryOutput, "interview": InterviewOutput, "reasoning": ReasoningOutput, "listen": ListenOutput, "medicines": MedicinesOutput, "command": CommandOutput, "conversation": ConversationOutput,
           "patient": PatientHistoryOutput, "report": ReportOutput, "check": CheckOutput}


def _check_references(task: str, output: dict, passages: list[dict]) -> dict:
    """Attach the cited passages and drop any reference that was not actually supplied."""
    if task != "reasoning":
        return output
    known = {p["ref"] for p in passages}
    for group in ("differentials", "red_flags", "investigations", "management"):
        for item in output.get(group, []):
            item["evidence_refs"] = [r for r in item["evidence_refs"] if r in known]
    output["evidence"] = passages
    return output


def _in_english(value, key: str = ""):
    """Whatever language was spoken, the doctor reads English. Words quoted from the record stay exact."""
    if isinstance(value, dict):
        return {k: _in_english(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_in_english(v, key) for v in value]
    if isinstance(value, str) and key not in ("quote", "quotes", "based_on") and speech.not_english(value):
        try:
            return speech.to_english(value)
        except speech.SpeechError:
            return value
    return value


def _unchecked_reports(db: Session, enc: Encounter, patient: Patient) -> list[dict]:
    """What the AI read from reports added to this consultation, so that later answers can use it. Labelled as unchecked until reviewed."""
    out = []
    for d in rows(db, Document, Document.encounter_id == enc.id, Document.analysis_status == "done"):
        a = d.analysis
        out.append({"reviewed_by_doctor": d.analysis_reviewed_at is not None, "date": str(d.report_date or "not recorded"),
                    "summary": scrub(a["summary"], patient), "findings": [scrub(f["text"], patient) for f in a["findings"]]})
    return out[-6:]


def _case(db: Session, enc: Encounter, task: str) -> dict:
    patient = get_or_404(db, Patient, enc.patient_id)
    questions = rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id, HistoryQuestion.status != "rejected")
    context = build_context(
        patient, patient_age(patient), enc, current_vitals(db, enc.id), questions,
        rows(db, Condition, Condition.patient_id == patient.id, Condition.status == "active"),
        rows(db, Allergy, Allergy.patient_id == patient.id, Allergy.status == "active"),
        rows(db, Medication, Medication.patient_id == patient.id, Medication.status.in_(["current", "unverified"])),
        rows(db, LabResult, LabResult.patient_id == patient.id, LabResult.status == "confirmed")[-20:])
    if task in ("reasoning", "listen", "check", "interview") and (found := _unchecked_reports(db, enc, patient)):
        context["reports_read_by_software"] = found
    if task in ("report", "check"):
        context["doctors_working_diagnosis"] = scrub(enc.assessment, patient) or "not recorded"
    if task == "medicines":  # only what was said counts, so nothing else is sent that could be mistaken for it
        return {"medicines_already_taken": context["medications"]}
    if task == "check":
        context["plan"] = scrub(enc.plan, patient) or "not recorded"
        context["tests_ordered"] = scrub(enc.investigations_ordered, patient) or "none recorded"
        context["medicines_prescribed_now"] = [" ".join(x for x in (o.drug, o.strength, o.dose, o.route, o.frequency, o.duration) if x)
                                               for o in rows(db, MedicationOrder, MedicationOrder.encounter_id == enc.id)]
    if task in ("history", "listen"):
        context["already_proposed_questions"] = [q["question"] for q in context["answers_to_history_questions"]] + [
            q.text for q in questions if q.answer_status == "unanswered"]
    return context


def run_task(db: Session, enc: Encounter, cur: Current, task: str, *, context: dict | None = None, heard: str = "",
             extra: dict | None = None, images: list[bytes] | None = None) -> AIInteraction:
    """`context` replaces the consultation's own case data. `heard` and `extra` add to it, already stripped of identifiers.

    `images` are JPEG pictures of a report. Nothing can be removed from a picture, so callers send one only when there is no text."""
    cfg = get_settings()
    context = context or _case(db, enc, task)
    if heard:
        context["transcript"] = heard
    context |= extra or {}
    passages = retrieve(db, " ".join([context["chief_complaint"], context["history"], context["examination"]])) \
        if task == "reasoning" else []
    item = AIInteraction(
        id=new_id(), encounter_id=enc.id, task=task, provider=cfg.ai_provider, model="unknown", prompt_version=PROMPT_VERSION,
        knowledge_version=", ".join(f"{p['title'][:30]} v{p['version']}" for p in passages)[:80],
        input_hash=hashlib.sha256(json.dumps(context, sort_keys=True).encode() + b"".join(images or [])).hexdigest(),
        encounter_revision=enc.revision, status="failed", requested_by=cur.user.id)
    db.commit()  # release locks while waiting for the provider

    start = time.monotonic()
    try:
        provider = providers.get_provider()
        item.provider, item.model = provider.name, provider.model
        result = provider.run(task, context, passages, SCHEMAS[task], item.id, images or [])
        item.model = provider.model
        item.output, item.status = _check_references(task, _in_english(result.model_dump()), passages), "ok"
    except providers.ProviderError as e:
        item.error = str(e)[:300]
    except Exception as e:  # a provider fault must never break the consultation
        log.error("AI task %s failed: %s", task, type(e).__name__)
        item.error = "The AI service failed unexpectedly."
    item.latency_ms = int((time.monotonic() - start) * 1000)
    db.add(item)
    record(db, f"ai.{task}", user=cur.user, entity="ai_interaction", entity_id=item.id, outcome=item.status,
           detail={"provider": item.provider, "model": item.model, "prompt": PROMPT_VERSION,
                   "knowledge": item.knowledge_version, "latency_ms": item.latency_ms})
    return item
