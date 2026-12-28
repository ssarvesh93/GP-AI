"""Structured output every AI provider must return. Anything that does not fit is rejected."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
    def _no_confidence_percentages(self):
        # SRS FR-CR-006: an uncalibrated percentage must never look like a validated probability.
        text = " ".join([self.uncertainty, self.problem_representation, *(d.rationale for d in self.differentials)])
        if re.search(r"\d\s*%\s*(?:confiden|probab|likel|chance|certain)|(?:confidence|probability|likelihood|chance)"
                     r"\s*(?:of|is|:|=)?\s*\d+(?:\.\d+)?\s*%", text, re.I):
            raise ValueError("Output contains an uncalibrated confidence percentage")
        if len(self.differentials) > 8 or len(self.investigations) > 8:
            raise ValueError("Output is longer than a doctor can usefully review")
        return self
