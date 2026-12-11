from typing import get_args

import pytest
from pydantic import ValidationError

from margin.agent.schema import AgentReview, IssueTypeName, LLMReview
from margin.data.schema import IssueType


def test_finding_types_match_the_claim_injector_exactly():
    assert set(get_args(IssueTypeName)) == set(IssueType.ALL)


def _raw(**overrides):
    raw = {
        "mdm": {"problems": "Moderate", "data": "low", "risk": "MODERATE"},
        "icd10": ["i10", "E119", "E11.9", "not a code"],
        "findings": [{"type": "Unsupported_Diagnosis", "code": "e559", "severity": "HIGH", "why": " no mention ", "quote": None}],
        "verdict": "Flag",
        "confidence": 0.8,
        "commentary": "ignored extra key",
    }
    raw.update(overrides)
    return raw


def test_llm_review_is_lenient_about_formatting():
    r = LLMReview.model_validate(_raw())
    assert r.mdm.problems == "moderate" and r.mdm.risk == "moderate"
    assert r.icd10 == ["I10", "E11.9"]  # normalized, de-duplicated, malformed dropped
    f = r.findings[0]
    assert (f.type, f.code, f.severity, f.why, f.quote) == ("unsupported_diagnosis", "E55.9", "high", "no mention", "")
    assert r.verdict == "flag"


def test_em_codes_are_kept_as_finding_codes():
    r = LLMReview.model_validate(_raw(findings=[{"type": "em_level_too_high", "code": "99214", "why": "x", "quote": "y"}]))
    assert r.findings[0].code == "99214"


@pytest.mark.parametrize(
    "overrides",
    [
        {"confidence": 1.5},
        {"verdict": "maybe"},
        {"mdm": {"problems": "huge", "data": "low", "risk": "low"}},
        {"findings": [{"type": "made_up_error", "why": "x"}]},
        {"mdm": None},
    ],
)
def test_llm_review_rejects_invalid_output(overrides):
    with pytest.raises(ValidationError):
        LLMReview.model_validate(_raw(**overrides))


def test_agent_review_rejects_long_explanations_and_bad_levels():
    base = {
        "verdict": "pass", "model_verdict": "pass", "recommended_em_level": "99213", "recommended_icd10": [],
        "mdm": {"problems": "low", "data": "low", "risk": "low"}, "findings": [], "confidence": 0.5,
        "ungrounded_findings": 0, "submitted_claim": {"em_level": "99213", "icd10_codes": []},
        "provider": "fake", "model": "m", "prompt_version": "v", "usage": {},
    }
    AgentReview.model_validate(base)
    with pytest.raises(ValidationError):
        AgentReview.model_validate({**base, "recommended_em_level": "99211"})
    with pytest.raises(ValidationError):
        AgentReview.model_validate({**base, "findings": [{
            "type": "em_level_too_high", "severity": "low", "explanation": "x" * 500, "evidence": "", "grounding": "grounded"}]})
