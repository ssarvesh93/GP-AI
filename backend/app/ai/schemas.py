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


class ListenOutput(Strict):
    """Suggestions for the doctor while the conversation is going on."""
    warning_signs: list[Point] = Field(description="Only warning features that were actually said or recorded.")
    questions: list[ProposedQuestion]
    considerations: list[Point] = Field(description="Conditions or checks the doctor may want to think about.")

    @model_validator(mode="after")
    def _check(self):
        _no_percentages(*(p.text + " " + p.reason for p in [*self.warning_signs, *self.considerations]))
        if len(self.questions) > 8 or len(self.considerations) > 8 or len(self.warning_signs) > 8:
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
