"""Data model. Entity names follow section 11.1 of the SRS and map to HL7 FHIR resources (see clinical/fhir.py)."""
from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, ClinicOwned, EncryptedText, JSONText, new_id, utcnow


class IdMixin:
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


# --- Organisation, people and access -------------------------------------------------

class Clinic(IdMixin, Base):
    __tablename__ = "clinics"
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(Text, default="")
    phone: Mapped[str] = mapped_column(String(40), default="")
    timezone: Mapped[str] = mapped_column(String(60), default="Asia/Kolkata")
    hfr_id: Mapped[str] = mapped_column(String(60), default="")
    privacy_notice_version: Mapped[str] = mapped_column(String(40), default="draft-1")
    city: Mapped[str] = mapped_column(String(80), default="", server_default="")
    district: Mapped[str] = mapped_column(String(80), default="", server_default="")
    state: Mapped[str] = mapped_column(String(80), default="", server_default="")
    country: Mapped[str] = mapped_column(String(80), default="India", server_default="India")
    next_patient_no: Mapped[int] = mapped_column(Integer, default=1)


class Subscription(IdMixin, Base):
    """Business data only. Never joined to clinical records."""
    __tablename__ = "subscriptions"
    clinic_id: Mapped[str] = mapped_column(ForeignKey("clinics.id"), unique=True)
    plan: Mapped[str] = mapped_column(String(60), default="Pilot")
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | suspended
    payment_state: Mapped[str] = mapped_column(String(20), default="not_required")
    period_end: Mapped[date | None] = mapped_column(Date)


class User(IdMixin, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str | None] = mapped_column(Text)
    mfa_secret: Mapped[str | None] = mapped_column(EncryptedText)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    mfa_last_step: Mapped[int] = mapped_column(Integer, default=0)  # stops a code being used twice
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None]


class Membership(IdMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("user_id", "clinic_id"),)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    clinic_id: Mapped[str] = mapped_column(ForeignKey("clinics.id"), index=True)
    roles: Mapped[list[str]] = mapped_column(JSONText)  # admin, doctor, technical
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    registration_no: Mapped[str] = mapped_column(String(80), default="")
    registration_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    council: Mapped[str] = mapped_column(String(120), default="", server_default="")
    qualification: Mapped[str] = mapped_column(String(120), default="", server_default="")
    voice: Mapped[dict[str, Any] | None] = mapped_column(JSONText)  # version 1.4.0 only, no longer used
    specialty: Mapped[str] = mapped_column(String(120), default="", server_default="")


class LoginSession(IdMixin, Base):
    __tablename__ = "login_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    clinic_id: Mapped[str] = mapped_column(ForeignKey("clinics.id"))
    last_seen: Mapped[datetime] = mapped_column(default=utcnow)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    device: Mapped[str] = mapped_column(String(200), default="")


class AccountToken(IdMixin, Base):
    """Single-use link for an invitation or a password reset. Only its hash is stored."""
    __tablename__ = "account_tokens"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    purpose: Mapped[str] = mapped_column(String(20))
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]


# --- Patient level -------------------------------------------------------------------

class Patient(IdMixin, ClinicOwned, Base):
    __tablename__ = "patients"
    __table_args__ = (UniqueConstraint("clinic_id", "local_id"),)
    local_id: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200), index=True)
    birth_date: Mapped[date | None] = mapped_column(Date)
    age_years: Mapped[int | None] = mapped_column(Integer)  # used only when birth date is unknown
    age_recorded_on: Mapped[date | None] = mapped_column(Date)
    sex: Mapped[str] = mapped_column(String(12), default="unknown")
    phone: Mapped[str | None] = mapped_column(EncryptedText)
    phone_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    email: Mapped[str | None] = mapped_column(EncryptedText)
    address: Mapped[str | None] = mapped_column(EncryptedText)
    # Where the patient lives, in separate fields. The two that say most about a person are encrypted.
    locality: Mapped[str | None] = mapped_column(EncryptedText)
    pin_code: Mapped[str | None] = mapped_column(EncryptedText)
    city: Mapped[str] = mapped_column(String(80), default="", server_default="")
    district: Mapped[str] = mapped_column(String(80), default="", server_default="")
    state: Mapped[str] = mapped_column(String(80), default="", server_default="")
    country: Mapped[str] = mapped_column(String(80), default="", server_default="")
    abha_id: Mapped[str | None] = mapped_column(EncryptedText)
    abha_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    abha_status: Mapped[str] = mapped_column(String(20), default="not_provided")
    family_history: Mapped[str] = mapped_column(Text, default="")
    social_history: Mapped[str] = mapped_column(Text, default="")
    # Whether allergies were asked about: unknown is never shown as "none".
    allergy_status: Mapped[str] = mapped_column(String(20), default="unknown")  # unknown | none_known | recorded
    contact_permissions: Mapped[dict[str, bool]] = mapped_column(JSONText, default=dict)  # {"sms": true}
    preferred_channel: Mapped[str] = mapped_column(String(12), default="none")
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class PrivacyRecord(IdMixin, ClinicOwned, Base):
    __tablename__ = "privacy_records"
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))  # clinic_notice | communication_permission
    notice_version: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))  # acknowledged | not_given | granted | withdrawn
    detail: Mapped[str] = mapped_column(String(200), default="")
    recorded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class HistoryEntry:
    """Shared by patient-level conditions, allergies and medications."""
    source: Mapped[str] = mapped_column(String(60), default="Doctor entry")
    verification: Mapped[str] = mapped_column(String(20), default="confirmed")  # confirmed | unverified
    original: Mapped[dict[str, Any] | None] = mapped_column(JSONText)  # first value, kept after a correction
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Condition(HistoryEntry, IdMixin, ClinicOwned, Base):
    __tablename__ = "conditions"
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    onset: Mapped[str] = mapped_column(String(60), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | historical | entered_in_error
    notes: Mapped[str] = mapped_column(Text, default="")


class Allergy(HistoryEntry, IdMixin, ClinicOwned, Base):
    __tablename__ = "allergies"
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    substance: Mapped[str] = mapped_column(String(200))
    reaction: Mapped[str] = mapped_column(String(200), default="")
    severity: Mapped[str] = mapped_column(String(20), default="unknown")
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | inactive | entered_in_error


class Medication(HistoryEntry, IdMixin, ClinicOwned, Base):
    """What the patient takes or took. Prescriptions live in MedicationOrder."""
    __tablename__ = "medications"
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    drug: Mapped[str] = mapped_column(String(200))
    strength: Mapped[str] = mapped_column(String(60), default="")
    dose: Mapped[str] = mapped_column(String(60), default="")
    route: Mapped[str] = mapped_column(String(40), default="")
    frequency: Mapped[str] = mapped_column(String(60), default="")
    # current | historical | discontinued | unverified | entered_in_error
    status: Mapped[str] = mapped_column(String(20), default="unverified")
    started_on: Mapped[date | None] = mapped_column(Date)
    ended_on: Mapped[date | None] = mapped_column(Date)


# --- Encounter level -----------------------------------------------------------------

class Encounter(IdMixin, ClinicOwned, Base):
    __tablename__ = "encounters"
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    doctor_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)  # draft | under_review | finalized
    revision: Mapped[int] = mapped_column(Integer, default=1)  # rises on every save; stops silent overwrites
    complaint: Mapped[str] = mapped_column(String(500), default="")
    duration_value: Mapped[int | None] = mapped_column(Integer)
    duration_unit: Mapped[str] = mapped_column(String(10), default="days")
    history: Mapped[str] = mapped_column(Text, default="")
    examination: Mapped[str] = mapped_column(Text, default="")
    assessment: Mapped[str] = mapped_column(Text, default="")  # the doctor's working diagnosis
    plan: Mapped[str] = mapped_column(Text, default="")
    investigations_ordered: Mapped[str] = mapped_column(Text, default="")
    follow_up_date: Mapped[date | None] = mapped_column(Date, index=True)
    follow_up_note: Mapped[str] = mapped_column(Text, default="")
    question_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    # What the doctor let GP-AI ask about in one go, and how far that is. See routers/interview.py.
    interview: Mapped[dict[str, Any] | None] = mapped_column(JSONText)
    # Medicines the doctor said, waiting to be saved. See clinical/dictation.py.
    heard_medicines: Mapped[dict[str, Any] | None] = mapped_column(JSONText)
    # A reminder the doctor asked for during the consultation. It is scheduled when the consultation is finalized.
    reminder_channel: Mapped[str | None] = mapped_column(String(12))
    amendment_reason: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    finalized_at: Mapped[datetime | None]
    finalized_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class EncounterVersion(IdMixin, ClinicOwned, Base):
    """Immutable copy of a finalized encounter, kept when it is later amended."""
    __tablename__ = "encounter_versions"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict[str, Any]] = mapped_column(JSONText)
    reason: Mapped[str] = mapped_column(Text, default="")
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"))


HEARD = "Heard in conversation"  # the source of a measurement that was spoken


class Observation(IdMixin, ClinicOwned, Base):
    __tablename__ = "observations"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    value: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20))
    measured_at: Mapped[datetime]
    source: Mapped[str] = mapped_column(String(60), default="Doctor entry")
    # confirmed (saved by the doctor) | waiting (heard, for the doctor to save) | not_used (heard, dismissed) | heard (version 1.2.0 only)
    verification: Mapped[str] = mapped_column(String(20), default="confirmed")
    heard: Mapped[str | None] = mapped_column(EncryptedText)  # the words a heard value came from
    entered_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    replaced_at: Mapped[datetime | None]  # set when a newer value was entered; the old one is kept


class HistoryQuestion(IdMixin, ClinicOwned, Base):
    __tablename__ = "history_questions"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    interaction_id: Mapped[str | None] = mapped_column(ForeignKey("ai_interactions.id"))
    text: Mapped[str] = mapped_column(Text)
    original_text: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, default="")
    origin: Mapped[str] = mapped_column(String(10), default="ai")  # ai | doctor
    status: Mapped[str] = mapped_column(String(12), default="proposed")  # proposed | authorized | rejected
    # unanswered | answered | negative | unknown | declined. Unanswered is never read as negative.
    answer_status: Mapped[str] = mapped_column(String(12), default="unanswered")
    answer: Mapped[str] = mapped_column(Text, default="")
    answer_original: Mapped[str | None] = mapped_column(EncryptedText)  # what was typed, when the answer was translated into English
    answered_by: Mapped[str] = mapped_column(String(10), default="")  # doctor | patient
    verified: Mapped[bool] = mapped_column(Boolean, default=False)
    position: Mapped[int] = mapped_column(Integer, default=0)
    topic: Mapped[str | None] = mapped_column(String(20))  # set when GP-AI asked it to complete a topic


class SafetyAlert(IdMixin, ClinicOwned, Base):
    __tablename__ = "safety_alerts"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    rule_id: Mapped[str] = mapped_column(String(40))
    rule_version: Mapped[str] = mapped_column(String(20))
    rule_status: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(12))  # critical | important | info
    title: Mapped[str] = mapped_column(String(200))
    trigger: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | acknowledged | no_longer_triggered
    disposition: Mapped[str] = mapped_column(Text, default="")
    acknowledged_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    acknowledged_at: Mapped[datetime | None]


class SafetyLimit(IdMixin, ClinicOwned, Base):
    """A limit this clinic has changed. Rows are never edited, so every earlier limit stays on record."""
    __tablename__ = "safety_limits"
    key: Mapped[str] = mapped_column(String(40), index=True)
    value: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(String(500))
    set_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    replaced_at: Mapped[datetime | None]
    replaced_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


# --- AI ------------------------------------------------------------------------------

class AIInteraction(IdMixin, ClinicOwned, Base):
    __tablename__ = "ai_interactions"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    task: Mapped[str] = mapped_column(String(30))
    provider: Mapped[str] = mapped_column(String(30))
    model: Mapped[str] = mapped_column(String(80))
    prompt_version: Mapped[str] = mapped_column(String(20))
    knowledge_version: Mapped[str] = mapped_column(String(80), default="")
    input_hash: Mapped[str] = mapped_column(String(64))  # reference to the input without copying it
    encounter_revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(12))  # ok | failed
    error: Mapped[str] = mapped_column(String(300), default="")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    output: Mapped[dict[str, Any] | None] = mapped_column(JSONText)
    requested_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class Suggestion(IdMixin, ClinicOwned, Base):
    __tablename__ = "suggestions"
    interaction_id: Mapped[str] = mapped_column(ForeignKey("ai_interactions.id"), index=True)
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # differential | investigation | management | red_flag
    position: Mapped[int] = mapped_column(Integer, default=0)
    content: Mapped[dict[str, Any]] = mapped_column(JSONText)
    action: Mapped[str] = mapped_column(String(12), default="pending")  # pending | accepted | modified | rejected | incorrect
    modified_text: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")
    acted_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    acted_at: Mapped[datetime | None]


class KnowledgeSource(IdMixin, ClinicOwned, Base):
    __tablename__ = "knowledge_sources"
    title: Mapped[str] = mapped_column(String(300))
    publisher: Mapped[str] = mapped_column(String(200))
    version: Mapped[str] = mapped_column(String(60))
    published_on: Mapped[date | None] = mapped_column(Date)
    scope: Mapped[str] = mapped_column(String(300), default="")
    owner: Mapped[str] = mapped_column(String(200), default="To be assigned")
    review_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | disabled | superseded
    approved: Mapped[bool] = mapped_column(Boolean, default=False)  # approved by the clinical lead
    keywords: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text)


# --- Recorded conversations ----------------------------------------------------------

class Recording(IdMixin, ClinicOwned, Base):
    """One stretch of recorded conversation. It cannot start without the patient's agreement."""
    __tablename__ = "recordings"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    status: Mapped[str] = mapped_column(String(12), default="recording")  # recording | stopped | deleted
    language: Mapped[str] = mapped_column(String(10), default="unknown")
    started_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    stopped_at: Mapped[datetime | None]
    deleted_reason: Mapped[str] = mapped_column(String(500), default="")


class RecordingPart(IdMixin, ClinicOwned, Base):
    """A few seconds of audio, saved as soon as it is spoken, or a line the doctor typed."""
    __tablename__ = "recording_parts"
    __table_args__ = (UniqueConstraint("recording_id", "seq"),)
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str | None] = mapped_column(String(80))  # empty for a typed line
    checksum: Mapped[str] = mapped_column(String(64), default="")
    seconds: Mapped[float] = mapped_column(Float, default=0)
    text: Mapped[str | None] = mapped_column(EncryptedText)  # in English
    command: Mapped[str | None] = mapped_column(EncryptedText)  # words meant for Drishti, left out of the text
    language: Mapped[str] = mapped_column(String(10), default="")
    status: Mapped[str] = mapped_column(String(12), default="waiting")  # waiting | done | silent | failed
    error: Mapped[str] = mapped_column(String(300), default="")


class ConversationSummary(IdMixin, ClinicOwned, Base):
    __tablename__ = "conversation_summaries"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    interaction_id: Mapped[str] = mapped_column(ForeignKey("ai_interactions.id"))
    content: Mapped[dict[str, str]] = mapped_column(JSONText)
    transcript_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft | approved | replaced
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]


class PatientSummary(IdMixin, ClinicOwned, Base):
    """Summary of the whole record. A new row is added each time, so earlier ones are kept."""
    __tablename__ = "patient_summaries"
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    interaction_id: Mapped[str] = mapped_column(ForeignKey("ai_interactions.id"))
    content: Mapped[dict[str, Any]] = mapped_column(JSONText)
    record_hash: Mapped[str] = mapped_column(String(64))  # the exact record summarised
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]


# --- Investigations, medication orders, documents ------------------------------------

class Document(IdMixin, ClinicOwned, Base):
    __tablename__ = "documents"
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("encounters.id"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    mime: Mapped[str] = mapped_column(String(60))
    size: Mapped[int] = mapped_column(Integer)
    checksum: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(80))
    extraction: Mapped[str] = mapped_column(String(20))  # extracted | manual_review
    extraction_note: Mapped[str] = mapped_column(String(300), default="")
    report_date: Mapped[date | None] = mapped_column(Date)
    analysis: Mapped[dict[str, Any] | None] = mapped_column(JSONText)  # what the AI read, unchecked until reviewed
    analysis_status: Mapped[str] = mapped_column(String(12), default="none", server_default="none")  # none | running | done | failed
    analysis_error: Mapped[str] = mapped_column(String(300), default="", server_default="")
    analysis_reviewed_by: Mapped[str | None] = mapped_column(String(32))  # a user; no key, so that the update only adds columns
    analysis_reviewed_at: Mapped[datetime | None]
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class LabResult(IdMixin, ClinicOwned, Base):
    __tablename__ = "lab_results"
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.id"), index=True)
    analyte: Mapped[str] = mapped_column(String(120))
    analyte_key: Mapped[str] = mapped_column(String(60), index=True)
    value_text: Mapped[str] = mapped_column(String(60))
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(40), default="")
    ref_low: Mapped[float | None] = mapped_column(Float)
    ref_high: Mapped[float | None] = mapped_column(Float)
    flag: Mapped[str] = mapped_column(String(12), default="no_range")  # low | high | within | no_range
    report_date: Mapped[date | None] = mapped_column(Date)
    certainty: Mapped[str] = mapped_column(String(12), default="clear")  # clear | uncertain | manual
    source_line: Mapped[str] = mapped_column(String(300), default="")
    original: Mapped[dict[str, Any] | None] = mapped_column(JSONText)
    status: Mapped[str] = mapped_column(String(12), default="proposed")  # proposed | confirmed | rejected
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]


class MedicationOrder(IdMixin, ClinicOwned, Base):
    __tablename__ = "medication_orders"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    drug: Mapped[str] = mapped_column(String(200))
    strength: Mapped[str] = mapped_column(String(60), default="")
    dose: Mapped[str] = mapped_column(String(60), default="")
    route: Mapped[str] = mapped_column(String(40), default="")
    frequency: Mapped[str] = mapped_column(String(60), default="")
    duration: Mapped[str] = mapped_column(String(60), default="")
    instructions: Mapped[str] = mapped_column(String(300), default="")
    prescribed_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class MedicationCheck(IdMixin, ClinicOwned, Base):
    __tablename__ = "medication_checks"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    plan_hash: Mapped[str] = mapped_column(String(64))  # the exact plan, allergies and current medicines checked
    source: Mapped[str] = mapped_column(String(200))
    source_version: Mapped[str] = mapped_column(String(60))
    findings: Mapped[list[dict[str, Any]]] = mapped_column(JSONText)
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]
    decision_note: Mapped[str] = mapped_column(Text, default="")


class ClinicalNote(IdMixin, ClinicOwned, Base):
    __tablename__ = "clinical_notes"
    encounter_id: Mapped[str] = mapped_column(ForeignKey("encounters.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # soap | instructions
    version: Mapped[int] = mapped_column(Integer, default=1)
    content: Mapped[dict[str, str]] = mapped_column(JSONText)
    status: Mapped[str] = mapped_column(String(12), default="draft")  # draft | approved | replaced
    source_revision: Mapped[int] = mapped_column(Integer)
    edited: Mapped[bool] = mapped_column(Boolean, default=False)
    author_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    approved_at: Mapped[datetime | None]


class Message(IdMixin, ClinicOwned, Base):
    __tablename__ = "messages"
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"), index=True)
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("encounters.id"))
    channel: Mapped[str] = mapped_column(String(12))
    recipient: Mapped[str] = mapped_column(EncryptedText)
    template: Mapped[str] = mapped_column(String(40))
    template_version: Mapped[str] = mapped_column(String(12))
    body: Mapped[str] = mapped_column(Text)
    send_at: Mapped[datetime]
    # scheduled | sending | sent | simulated | failed | cancelled
    status: Mapped[str] = mapped_column(String(12), default="scheduled", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(String(300), default="")
    sent_at: Mapped[datetime | None]
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


# --- Cases without identity, for spotting illness by area ----------------------------------

class CaseRecord(ClinicOwned, Base):
    """One finalized consultation with everything that names the patient left out.

    It holds no patient, consultation, doctor or time: only the week, an age band and an area. `case_key` is a keyed hash
    that lets an amendment replace its own row; it cannot be turned back into a consultation without the encryption key.
    """
    __tablename__ = "case_records"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_key: Mapped[str] = mapped_column(String(64), unique=True)
    week: Mapped[date] = mapped_column(Date, index=True)  # the Monday
    age_band: Mapped[str] = mapped_column(String(10))
    sex: Mapped[str] = mapped_column(String(12))
    locality: Mapped[str] = mapped_column(String(80), default="")
    pin_area: Mapped[str] = mapped_column(String(3), default="")  # first three digits only
    city: Mapped[str] = mapped_column(String(80), default="")
    district: Mapped[str] = mapped_column(String(80), default="", index=True)
    state: Mapped[str] = mapped_column(String(80), default="", index=True)
    country: Mapped[str] = mapped_column(String(80), default="", index=True)
    place_source: Mapped[str] = mapped_column(String(10))  # patient | clinic | unknown
    code_list: Mapped[str] = mapped_column(String(20))  # version of the list that produced the codes


class CaseCode(ClinicOwned, Base):
    """A symptom, diagnosis or medicine of one case, as a code from data/illness_codes.json. Never free text."""
    __tablename__ = "case_codes"
    __table_args__ = (UniqueConstraint("case_id", "kind", "code"), Index("ix_case_codes_kind_code", "kind", "code"))
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("case_records.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # symptom | diagnosis | medicine_taken | medicine_given
    code: Mapped[str] = mapped_column(String(60))
    certainty: Mapped[str] = mapped_column(String(10), default="stated")  # stated | suspected


# --- Governance ----------------------------------------------------------------------

class Incident(IdMixin, ClinicOwned, Base):
    __tablename__ = "incidents"
    encounter_id: Mapped[str | None] = mapped_column(ForeignKey("encounters.id"))
    feature: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open | closed
    resolution: Mapped[str] = mapped_column(Text, default="")
    reported_by: Mapped[str] = mapped_column(ForeignKey("users.id"))


class AuditEvent(Base):
    """Append-only. Each event includes the hash of the one before it, so edits and deletions are detectable."""
    __tablename__ = "audit_events"
    __table_args__ = (UniqueConstraint("chain", "seq"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    chain: Mapped[str] = mapped_column(String(32), index=True)  # clinic id, or "system"
    seq: Mapped[int] = mapped_column(Integer)
    at: Mapped[datetime]
    actor_id: Mapped[str | None] = mapped_column(String(32))
    actor: Mapped[str] = mapped_column(String(254), default="")
    action: Mapped[str] = mapped_column(String(60), index=True)
    entity: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str] = mapped_column(String(32), default="")
    outcome: Mapped[str] = mapped_column(String(12), default="ok")
    detail: Mapped[dict[str, Any]] = mapped_column(JSONText, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class AuditHead(Base):
    """Latest position of each audit chain. Updating it serialises writers."""
    __tablename__ = "audit_heads"
    chain: Mapped[str] = mapped_column(String(32), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, default=0)
    hash: Mapped[str] = mapped_column(String(64), default="")
