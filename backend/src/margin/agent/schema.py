"""Pydantic models for the review agent.

Two layers:
- LLMReview: exactly what the model returns. Short keys (why, quote) keep output
  tokens down; validators are lenient about case and code formatting.
- AgentReview: the validated result we expose, with the E/M level computed by
  our MDM calculator, grounding status for every finding, and provenance.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from margin.data.mdm import EM_CODES
from margin.data.schema import MDM_ELEMENT_LEVELS, IssueType, normalize_code

# Built from the shared constants so the agent can never drift from the claim injector.
IssueTypeName = Literal[IssueType.ALL]  # type: ignore[valid-type]
MDMValue = Literal[MDM_ELEMENT_LEVELS]  # type: ignore[valid-type]
EMCode = Literal[EM_CODES]  # type: ignore[valid-type]
Severity = Literal["low", "medium", "high"]
Verdict = Literal["pass", "flag"]
# grounded: evidence quote found in the note. ungrounded: quote not found.
# not_applicable: no quote expected (an undocumented diagnosis, or a level finding we derived).
Grounding = Literal["grounded", "ungrounded", "not_applicable"]

MAX_EXPLANATION_CHARS = 200


def _lower(value: Any) -> Any:
    return value.strip().lower() if isinstance(value, str) else value


def normalize_finding_code(value: Any) -> str | None:
    """An E/M code (5 digits) or an ICD-10-CM code; None if neither."""
    if not isinstance(value, str) or not value.strip():
        return None
    v = value.strip()
    return v if v in EM_CODES else normalize_code(v)


class MDMRating(BaseModel):
    problems: MDMValue
    data: MDMValue
    risk: MDMValue

    _lower = field_validator("problems", "data", "risk", mode="before")(staticmethod(_lower))


class Claim(BaseModel):
    em_level: EMCode
    icd10_codes: list[str]


# --- what the model returns -------------------------------------------------


class LLMFinding(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: IssueTypeName
    code: str | None = None
    severity: Severity = "medium"
    why: str = ""
    quote: str = ""

    _lower = field_validator("type", "severity", mode="before")(staticmethod(_lower))

    @field_validator("code", mode="before")
    @staticmethod
    def _code(value: Any) -> str | None:
        return normalize_finding_code(value)

    @field_validator("why", "quote", mode="before")
    @staticmethod
    def _text(value: Any) -> str:
        return "" if value is None else str(value).strip()


class LLMReview(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mdm: MDMRating
    icd10: list[str] = Field(default_factory=list)
    findings: list[LLMFinding] = Field(default_factory=list)
    verdict: Verdict
    confidence: float = Field(ge=0.0, le=1.0)

    _lower = field_validator("verdict", mode="before")(staticmethod(_lower))

    @field_validator("icd10", mode="before")
    @staticmethod
    def _codes(value: Any) -> list[str]:
        """Normalize, drop malformed entries, and de-duplicate in order."""
        out: list[str] = []
        for raw in value if isinstance(value, list) else []:
            code = normalize_code(raw)
            if code and code not in out:
                out.append(code)
        return out


# --- what the agent exposes --------------------------------------------------


class Finding(BaseModel):
    type: IssueTypeName
    severity: Severity
    code: str | None = None
    explanation: str = Field(max_length=MAX_EXPLANATION_CHARS)
    evidence: str
    grounding: Grounding
    source: Literal["model", "derived"] = "model"


class AgentReview(BaseModel):
    note_id: str | None = None
    dataset: str | None = None
    verdict: Verdict
    model_verdict: Verdict
    recommended_em_level: EMCode
    recommended_icd10: list[str]
    mdm: MDMRating
    findings: list[Finding]
    confidence: float = Field(ge=0.0, le=1.0)
    ungrounded_findings: int
    submitted_claim: Claim
    provider: str
    model: str
    prompt_version: str
    usage: dict[str, Any]
    warnings: list[str] = Field(default_factory=list)
    model_output: dict[str, Any] = Field(default_factory=dict)  # raw JSON from the model, for offline re-processing
