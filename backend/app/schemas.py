"""Request bodies. Limits here reject impossible values; clinical thresholds live in clinical/safety.py."""
from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Brief = Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)]
Long = Annotated[str, StringConstraints(max_length=20000)]
Email = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, max_length=254,
                                         pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")]
Channel = Literal["sms", "email", "whatsapp"]
Place = Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Body):
    email: Email
    password: str = Field(max_length=200)
    code: Brief = ""
    clinic_id: str | None = None


Detail = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]


class RegisterDoctor(Body):
    name: Required
    email: Email
    password: str = Field(max_length=200)
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^(\+?[0-9][0-9 \-]{6,18})?$")] = ""
    qualification: Detail = ""
    specialty: Detail = ""
    council: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    registration_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    clinic_name: Required
    clinic_address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    clinic_city: Place = ""
    clinic_district: Place = ""
    clinic_state: Place = ""
    clinic_country: Place = "India"
    declaration: Literal[True]


class ForgotPassword(Body):
    email: Email


class SetPassword(Body):
    token: str = Field(max_length=200)
    password: str = Field(max_length=200)


class ChangePassword(Body):
    current_password: str = Field(max_length=200)
    new_password: str = Field(max_length=200)


class MfaCode(Body):
    code: Brief
    password: str = Field(default="", max_length=200)


class PatientIn(Body):
    name: Required
    birth_date: date | None = None
    age_years: int | None = Field(default=None, ge=0, le=125)
    sex: Literal["female", "male", "other", "unknown"] = "unknown"
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^(\+?[0-9][0-9 \-]{6,18})?$")] = ""
    email: Email | Literal[""] = ""
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    locality: Place = ""
    city: Place = ""
    district: Place = ""
    state: Place = ""
    country: Place = ""
    pin_code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^([A-Za-z0-9][A-Za-z0-9 \-]{2,9})?$")] = ""
    abha_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    family_history: Long = ""
    social_history: Long = ""
    allergy_status: Literal["unknown", "none_known", "recorded"] = "unknown"
    preferred_channel: Channel | Literal["none"] = "none"
    contact_permissions: dict[Channel, bool] = {}

    @field_validator("birth_date")
    @classmethod
    def _past(cls, v):
        if v and (v > date.today() or v.year < 1900):
            raise ValueError("Enter a valid date of birth.")
        return v

    @field_validator("abha_id")
    @classmethod
    def _abha(cls, v):
        digits = v.replace("-", "").replace(" ", "")
        if v and "@" not in v and not (digits.isdigit() and len(digits) == 14):
            raise ValueError("Enter a 14-digit ABHA number or an ABHA address such as name@abdm.")
        return v if "@" in v else digits


class PatientCreate(PatientIn):
    notice_acknowledged: bool = False


class ConditionIn(Body):
    name: Required
    onset: Brief = ""
    status: Literal["active", "historical", "entered_in_error"] = "active"
    notes: Long = ""
    source: Brief = "Doctor entry"
    verification: Literal["confirmed", "unverified"] = "confirmed"


class AllergyIn(Body):
    substance: Required
    reaction: Short = ""
    severity: Literal["unknown", "mild", "moderate", "severe"] = "unknown"
    status: Literal["active", "inactive", "entered_in_error"] = "active"
    source: Brief = "Doctor entry"
    verification: Literal["confirmed", "unverified"] = "confirmed"


class MedicationIn(Body):
    drug: Required
    strength: Brief = ""
    dose: Brief = ""
    route: Annotated[str, StringConstraints(max_length=40)] = ""
    frequency: Brief = ""
    status: Literal["current", "historical", "discontinued", "unverified", "entered_in_error"] = "unverified"
    started_on: date | None = None
    ended_on: date | None = None
    source: Brief = "Doctor entry"
    verification: Literal["confirmed", "unverified"] = "confirmed"

    @model_validator(mode="after")
    def _dates(self):
        if self.started_on and self.ended_on and self.ended_on < self.started_on:
            raise ValueError("The end date is before the start date.")
        return self


class EncounterCreate(Body):
    patient_id: str


class EncounterPatch(Body):
    revision: int
    complaint: Annotated[str, StringConstraints(max_length=500)] | None = None
    duration_value: int | None = Field(default=None, ge=0, le=999)
    duration_unit: Literal["hours", "days", "weeks", "months", "years"] | None = None
    history: Long | None = None
    examination: Long | None = None
    assessment: Long | None = None
    plan: Long | None = None
    investigations_ordered: Long | None = None
    follow_up_date: date | None = None
    follow_up_note: Long | None = None


# Physically possible ranges. Outside these, the entry is a typing or unit error.
VITALS = {
    "systolic": ("mmHg", 30, 320), "diastolic": ("mmHg", 10, 220), "pulse": ("/min", 10, 350),
    "temperature": ("°C", 25, 45), "resp_rate": ("/min", 2, 100), "spo2": ("%", 20, 100), "weight": ("kg", 0.3, 400), "glucose": ("mg/dL", 10, 1500),
}
VITAL_LABELS = {"systolic": "Systolic BP", "diastolic": "Diastolic BP", "pulse": "Pulse", "temperature": "Temperature",
                "resp_rate": "Respiratory rate", "spo2": "SpO₂", "weight": "Weight", "glucose": "Blood sugar"}


class VitalsIn(Body):
    """A set of measurements. Absent values stay absent; null removes a value entered by mistake."""
    values: dict[Literal["systolic", "diastolic", "pulse", "temperature", "resp_rate", "spo2", "weight", "glucose"], float | None]
    measured_at: AwareDatetime | None = None
    # Heard values that were on the screen. One heard a moment later stays waiting. None: all of them were.
    heard: list[Annotated[str, StringConstraints(max_length=40)]] | None = Field(None, max_length=50)

    @model_validator(mode="after")
    def _plausible(self):
        for k, v in self.values.items():
            unit, low, high = VITALS[k]
            if v is not None and not low <= v <= high:
                raise ValueError(f"{VITAL_LABELS[k]} must be between {low} and {high} {unit}. Check the value and unit.")
        return self


class Acknowledge(Body):
    disposition: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=1000)]


class Reason(Body):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class Revision(Body):
    revision: int


class QuestionIn(Body):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


LanguageCode = Annotated[str, StringConstraints(pattern=r"^(unknown|[a-z]{2,3}-IN)$")]


class QuestionPatch(Body):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)] | None = None
    status: Literal["proposed", "authorized", "rejected"] | None = None
    answer_status: Literal["unanswered", "answered", "negative", "unknown", "declined"] | None = None
    answer: Annotated[str, StringConstraints(max_length=2000)] | None = None
    answered_by: Literal["doctor", "patient"] | None = None
    verified: bool | None = None
    # Set when the answer was typed on a screen in this language, so it may be in that language, also in English letters.
    typed_in: LanguageCode | None = None


class QuestionMode(Body):
    on: bool


class SuggestionAction(Body):
    action: Literal["pending", "accepted", "modified", "rejected", "incorrect"]
    modified_text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""

    @model_validator(mode="after")
    def _needs_text(self):
        if self.action == "modified" and not self.modified_text:
            raise ValueError("Enter your modified wording.")
        return self


class LabResultIn(Body):
    analyte: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    value_text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    unit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)] = ""
    ref_low: float | None = None
    ref_high: float | None = None
    report_date: date | None = None


class LabReview(LabResultIn):
    status: Literal["confirmed", "rejected"]


class OrderIn(Body):
    drug: Required
    strength: Brief = ""
    dose: Brief = ""
    route: Annotated[str, StringConstraints(max_length=40)] = ""
    frequency: Brief = ""
    duration: Brief = ""
    instructions: Annotated[str, StringConstraints(max_length=300)] = ""


class DrishtiStart(Body):
    consent: Literal[True]  # the doctor confirms that the patient agreed


class DrishtiSay(Body):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class HeardMedicine(Body):
    id: Annotated[str, StringConstraints(max_length=36)]
    rev: int
    order: OrderIn


class HeardMedicinesSave(Body):
    items: Annotated[list[HeardMedicine], Field(min_length=1, max_length=30)]


class HeardMedicinesDismiss(Body):
    ids: Annotated[list[Annotated[str, StringConstraints(max_length=36)]], Field(min_length=1, max_length=30)]


class CheckReview(Body):
    decision_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] = ""


class NoteEdit(Body):
    content: dict[Annotated[str, StringConstraints(max_length=30)], Long]


class ReminderIn(Body):
    channel: Channel
    send_at: AwareDatetime | None = None


class ReminderPlan(Body):
    """`agreed`: the doctor confirms that the patient agrees to this channel. `email` is kept only if the patient has none yet."""
    channel: Channel | None
    agreed: bool = False
    email: Email | Literal[""] = ""


class InviteUser(Body):
    email: Email
    name: Required
    roles: list[Literal["admin", "doctor", "technical"]] = Field(min_length=1)
    registration_no: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""
    council: Detail = ""
    qualification: Detail = ""
    specialty: Detail = ""


class MemberPatch(Body):
    roles: list[Literal["admin", "doctor", "technical"]] | None = Field(default=None, min_length=1)
    active: bool | None = None
    registration_no: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] | None = None
    registration_verified: bool | None = None
    council: Detail | None = None
    qualification: Detail | None = None
    specialty: Detail | None = None


class ClinicPatch(Body):
    name: Required | None = None
    address: Short | None = None
    phone: Annotated[str, StringConstraints(max_length=40)] | None = None
    city: Place | None = None
    district: Place | None = None
    state: Place | None = None
    country: Place | None = None
    timezone: Brief | None = None
    hfr_id: Brief | None = None
    privacy_notice_version: Annotated[str, StringConstraints(min_length=1, max_length=40)] | None = None


class SubscriptionPatch(Body):
    status: Literal["active", "suspended"]
    payment_state: Literal["not_required", "paid", "due", "overdue"] = "not_required"
    period_end: date | None = None


class KnowledgeIn(Body):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]
    publisher: Required
    version: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    published_on: date | None = None
    scope: Short = ""
    owner: Short = "To be assigned"
    review_date: date | None = None
    keywords: Annotated[str, StringConstraints(max_length=1000)] = ""
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=20000)]


class KnowledgeStatus(Body):
    status: Literal["active", "disabled", "superseded"]


class IncidentIn(Body):
    encounter_id: str | None = None
    feature: Literal["history_assistant", "clinical_reasoning", "safety_rules", "lab_extraction", "medication_check",
                     "documentation", "other"]
    severity: Literal["low", "moderate", "high", "critical"]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)]


class IncidentClose(Body):
    resolution: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2000)]


# --- Recorded conversations and summaries ------------------------------------------------

class RecordingStart(Body):
    consent: Literal[True]  # the doctor confirms that the patient agreed
    language: LanguageCode = "unknown"


class LineIn(Body):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class AskIn(Body):
    interaction_id: str = Field(max_length=32)
    indexes: list[Annotated[int, Field(ge=0, le=20)]] = Field(min_length=1, max_length=10)
    ask_patient: bool = False


class InterviewIn(Body):
    topics: list[Annotated[str, StringConstraints(max_length=20)]] = Field(min_length=1, max_length=20)


class SpeechIn(Body):
    language: LanguageCode = "en-IN"


class PhraseIn(SpeechIn):
    key: Annotated[str, StringConstraints(max_length=20)]


class SummaryEdit(Body):
    content: dict[str, Long]
    approve: bool = False


class SummaryRequest(Body):
    refresh: bool = False


# --- Alert limits and AI reading of reports ----------------------------------------------------

class LimitChange(Body):
    """New values by limit. null goes back to the default."""
    values: dict[Annotated[str, StringConstraints(max_length=40)], float | None] = Field(min_length=1)
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]
