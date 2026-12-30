"""Structured output every AI provider must return. Anything that does not fit is rejected."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


def _no_percentages(*texts: str) -> None:
    # SRS FR-CR-006: an uncalibrated percentage must never look like a validated probability.
    if re.search(r"\d\s*%\s*(?:confiden|probab|likel|chance|certain)|(?:confidence|probability|likelihood|chance)"
                 r"\s*(?:of|is|:|=)?\s*\d+(?:\.\d+)?\s*%", " ".join(texts), re.I):
        raise ValueError("Output contains an uncalibrated confidence percentage")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProposedQuestion(Strict):
    text: str = Field(description="One short, plain-English question the doctor could ask the patient.")
    reason: str = Field(description="Why this missing detail matters for this complaint.")


class HistoryOutput(Strict):
    questions: list[ProposedQuestion]


TopicKey = Literal["main", "duration", "course", "severity", "symptoms", "warning", "past", "medicines", "allergies", "pregnancy", "exposure"]


class TopicState(Strict):
    topic: TopicKey
    state: Literal["known", "missing", "unavailable", "not_needed"]
    quote: str = Field(description="For a known topic: the exact words from the case that show it. Otherwise an empty string.")


class NextQuestion(Strict):
    topic: TopicKey
    text: str = Field(description="One short, plain-English question to read aloud to the patient.")
    reason: str = Field(description="For the doctor: why this is asked now.")


class InterviewOutput(Strict):
    topics: list[TopicState]
    questions: list[NextQuestion] = Field(description="The one question to ask next. Empty only when no topic is missing.")


class Differential(Strict):
    condition: str
    rationale: str
    supporting: list[str] = Field(description="Recorded findings that support this. Quote only what was supplied.")
    against: list[str] = Field(description="Recorded findings that make this less likely.")
    missing: list[str] = Field(description="Information still needed to assess this.")
    evidence_strength: Literal["stronger", "partial", "limited"]
    evidence_refs: list[str] = Field(description="Reference IDs of supplied knowledge passages used, such as K1.")


class Consideration(Strict):
    text: str
    reason: str
    evidence_refs: list[str]


class ReasoningOutput(Strict):
    problem_representation: str
    sufficient_information: bool
    differentials: list[Differential]
    red_flags: list[Consideration]
    investigations: list[Consideration]
    management: list[Consideration]
    missing_information: list[str]
    uncertainty: str
    limitations: str

    @model_validator(mode="after")
    def _check(self):
        _no_percentages(self.uncertainty, self.problem_representation, *(d.rationale for d in self.differentials))
        if len(self.differentials) > 8 or len(self.investigations) > 8:
            raise ValueError("Output is longer than a doctor can usefully review")
        return self


class Point(Strict):
    text: str
    reason: str = Field(description="What was said or recorded that led to this.")


class Measurement(Strict):
    """A measurement of this patient, taken now and said aloud."""
    name: Literal["systolic", "diastolic", "pulse", "temperature", "resp_rate", "spo2", "weight", "glucose"]
    value: float
    quote: str = Field(description="The exact words from the transcript that contain the number.")


class ListenOutput(Strict):
    """Suggestions for the doctor while the conversation is going on."""
    warning_signs: list[Point] = Field(description="Only warning features that were actually said or recorded.")
    questions: list[ProposedQuestion]
    considerations: list[Point] = Field(description="Conditions or checks the doctor may want to think about.")
    measurements: list[Measurement] = Field(description="Readings taken from the patient during this conversation. Empty when there are none.")

    @model_validator(mode="after")
    def _check(self):
        _no_percentages(*(p.text + " " + p.reason for p in [*self.warning_signs, *self.considerations]))
        if len(self.questions) > 8 or len(self.considerations) > 8 or len(self.warning_signs) > 8:
            raise ValueError("Output is longer than a doctor can usefully review")
        return self


class CommandOutput(Strict):
    command: Literal["open:history", "open:exam", "open:assessment", "open:tests", "open:medicines", "open:plan", "open:signoff", "next", "back",
                     "show_suggestions", "hide_suggestions", "suggest_questions", "ask_patient", "stop_asking", "start_recording", "stop_recording",
                     "summarise", "patient_summary", "review_case", "analyse_reports", "check_medicines", "find_medicines", "write:complaint", "write:history",
                     "write:examination", "write:assessment", "write:plan", "write:investigations_ordered", "write:follow_up_note", "save_values",
                     "save_medicines", "prescribe", "prepare_note", "finish", "follow_up", "reminder", "reminder:email", "reminder:whatsapp", "reminder:sms", "whats_left", "reopen", "print", "add_report", "photo", "phone_camera", "mute", "unmute", "close", "help", "off", "none"]


class SpokenMedicine(Strict):
    drug: str = Field(description="Name of the medicine only. Correct the spelling when the medicine is certain. Keep a brand name as said.")
    strength: str = Field(description="Such as 500 mg. Empty when not said.")
    dose: str = Field(description="Amount each time, such as 1 tablet. Empty when not said.")
    route: str = Field(description="Such as Oral, Inhaled, Topical, Eye drops. Empty when neither said nor clear from the form, such as tablet or syrup.")
    frequency: str = Field(description="Such as Twice daily. Empty when not said.")
    duration: str = Field(description="Such as 5 days or 1 week, with the number that was said. Empty when not said.")
    instructions: str = Field(description="Such as After food. Empty when not said.")
    quotes: list[str] = Field(description="Every sentence that names this medicine or gives one of the details above, copied exactly.")
    name_is_clear: bool = Field(description="False when the name may be misheard.")
    withdrawn: bool = Field(description="True when the doctor later took this medicine back.")


class MedicinesOutput(Strict):
    """Medicines the doctor prescribes in this conversation."""
    medicines: list[SpokenMedicine]

    @model_validator(mode="after")
    def _check(self):
        if len(self.medicines) > 30:
            raise ValueError("Output is longer than a doctor can usefully review")
        return self


class ConversationOutput(Strict):
    summary: str = Field(description="Three to six sentences a doctor can read in seconds.")
    symptoms: list[str] = Field(description="Symptoms the patient reported, with timing when it was said.")
    denied: list[str] = Field(description="Symptoms the patient clearly said they do not have.")
    background: list[str] = Field(description="Past illness, medicines, allergies, family or social details that were mentioned.")
    advice: list[str] = Field(description="Findings, advice and plans the doctor stated.")
    unclear: list[str] = Field(description="Anything contradictory, inaudible or uncertain that the doctor should check.")


class VisitSummary(Strict):
    date: str
    text: str


class PatientHistoryOutput(Strict):
    overview: str
    problems: list[str]
    medicines_and_allergies: list[str]
    visits: list[VisitSummary]
    results: list[str]
    to_check: list[str] = Field(description="Gaps, contradictions, overdue follow-up and unverified items.")


class ReportValue(Strict):
    name: str = Field(description="The test name as printed.")
    value: str = Field(description="The result exactly as printed, without the unit.")
    unit: str
    range_from: float | None = Field(description="Lower end of the reference range printed on this report, or null.")
    range_to: float | None = Field(description="Upper end of the reference range printed on this report, or null.")


class ReportFinding(Strict):
    text: str
    importance: Literal["urgent", "important", "routine"]


class ReportOutput(Strict):
    """One uploaded report, scan or photo, read for the doctor."""
    kind: Literal["lab_report", "imaging_report", "scan_image", "ecg", "prescription", "discharge_summary", "other"]
    readable: bool = Field(description="False when the file is too unclear to read, or is not a medical document.")
    name_printed: str = Field(description="The patient name printed on the document, or an empty string. Used only to compare, then thrown away.")
    report_date: str = Field(description="Date of the test or sample as YYYY-MM-DD, or an empty string.")
    summary: str = Field(description="Two to four sentences a doctor can read in seconds.")
    values: list[ReportValue]
    findings: list[ReportFinding] = Field(description="Most important first. Up to 10.")
    fits_case: list[str] = Field(description="How this fits, or does not fit, with the symptoms and findings of this consultation.")
    to_check: list[str] = Field(description="Anything unclear, cut off, contradictory or that needs a specialist to read.")

    @model_validator(mode="after")
    def _check(self):
        _no_percentages(self.summary, *(f.text for f in self.findings), *self.fits_case)
        if len(self.values) > 120 or len(self.findings) > 15:
            raise ValueError("Output is longer than a doctor can usefully review")
        return self


class Mismatch(Strict):
    kind: Literal["medicine_and_diagnosis", "medicine_and_patient", "medicine_and_report", "diagnosis_and_findings", "diagnosis_and_report",
                  "missing_treatment", "other"]
    severity: Literal["important", "caution"]
    title: str = Field(description="The mismatch in under 12 words.")
    detail: str = Field(description="Why these do not fit together, in one or two sentences.")
    based_on: list[str] = Field(description="The recorded facts that conflict, quoted from the case.")
    consider: str = Field(description="What the doctor could check or reconsider. Not an order.")


class CheckOutput(Strict):
    mismatches: list[Mismatch]

    @model_validator(mode="after")
    def _check(self):
        _no_percentages(*(m.title + " " + m.detail for m in self.mismatches))
        if len(self.mismatches) > 8:
            raise ValueError("Output is longer than a doctor can usefully review")
        return self
