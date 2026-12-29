"""The only entry point for AI calls: retrieves evidence, calls the provider, validates, and records the interaction."""
import hashlib
import json
import logging
import time

from sqlalchemy.orm import Session

from ..audit import record
from ..clinical.knowledge import retrieve
from ..config import get_settings
from ..db import new_id
from ..models import (AIInteraction, Allergy, Condition, Encounter, HistoryQuestion, LabResult, Medication, Patient)
from ..security import Current, get_or_404
from ..services import current_vitals, patient_age, rows
from . import providers
from .deidentify import build_context
from .prompts import PROMPT_VERSION
from .schemas import ConversationOutput, HistoryOutput, ListenOutput, PatientHistoryOutput, ReasoningOutput

log = logging.getLogger("gpai.ai")
SCHEMAS = {"history": HistoryOutput, "reasoning": ReasoningOutput, "listen": ListenOutput, "conversation": ConversationOutput,
           "patient": PatientHistoryOutput}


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


def _case(db: Session, enc: Encounter, task: str) -> dict:
    patient = get_or_404(db, Patient, enc.patient_id)
    questions = rows(db, HistoryQuestion, HistoryQuestion.encounter_id == enc.id, HistoryQuestion.status != "rejected")
    context = build_context(
        patient, patient_age(patient), enc, current_vitals(db, enc.id), questions,
        rows(db, Condition, Condition.patient_id == patient.id, Condition.status == "active"),
        rows(db, Allergy, Allergy.patient_id == patient.id, Allergy.status == "active"),
        rows(db, Medication, Medication.patient_id == patient.id, Medication.status.in_(["current", "unverified"])),
        rows(db, LabResult, LabResult.patient_id == patient.id, LabResult.status == "confirmed")[-20:])
    if task in ("history", "listen"):
        context["already_proposed_questions"] = [q["question"] for q in context["answers_to_history_questions"]] + [
            q.text for q in questions if q.answer_status == "unanswered"]
    return context


def run_task(db: Session, enc: Encounter, cur: Current, task: str, *, context: dict | None = None, heard: str = "") -> AIInteraction:
    """`context` replaces the consultation's own case data. `heard` adds a transcript, already stripped of identifiers."""
    cfg = get_settings()
    context = context or _case(db, enc, task)
    if heard:
        context["transcript"] = heard
    passages = retrieve(db, " ".join([context["chief_complaint"], context["history"], context["examination"]])) \
        if task == "reasoning" else []
    item = AIInteraction(
        id=new_id(), encounter_id=enc.id, task=task, provider=cfg.ai_provider, model="unknown", prompt_version=PROMPT_VERSION,
        knowledge_version=", ".join(f"{p['title'][:30]} v{p['version']}" for p in passages)[:80],
        input_hash=hashlib.sha256(json.dumps(context, sort_keys=True).encode()).hexdigest(),
        encounter_revision=enc.revision, status="failed", requested_by=cur.user.id)
    db.commit()  # release locks while waiting for the provider

    start = time.monotonic()
    try:
        provider = providers.get_provider()
        item.provider, item.model = provider.name, provider.model
        result = provider.run(task, context, passages, SCHEMAS[task], item.id)
        item.model = provider.model
        item.output, item.status = _check_references(task, result.model_dump(), passages), "ok"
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
