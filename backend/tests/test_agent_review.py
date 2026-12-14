"""Review agent logic with a mocked LLM (no API calls)."""

import json
import logging

import pytest

from margin.agent import review as agent
from margin.agent.prompt import SYSTEM_PROMPT, build_user_prompt
from margin.data.schema import IssueType
from margin.llm.provider import BaseProvider, Usage

NOTE_TEXT = """CHIEF COMPLAINT

Follow-up.

HISTORY OF PRESENT ILLNESS

Past medical history of gout. Home blood-pressure readings running high.

ASSESSMENT AND PLAN

1. Essential hypertension, uncontrolled.
   Plan: Increase lisinopril to 20 mg daily. Ordered basic metabolic panel.
"""

NOTE = {
    "note_id": "syn-0001",
    "note_text": NOTE_TEXT,
    "submitted_claim": {"em_level": "99214", "icd10_codes": ["I10", "M10.9"]},
}


class MockLLM(BaseProvider):
    name = "mock"

    def __init__(self, response):
        super().__init__("mock-model", role="agent")
        self.response = response
        self.prompts = []

    def _call(self, system, user, *, json_mode, max_tokens):
        self.prompts.append((system, user, max_tokens))
        text = self.response if isinstance(self.response, str) else json.dumps(self.response)
        return text, Usage(input_tokens=1100, output_tokens=120)


def response(findings, mdm=("moderate", "low", "moderate"), icd10=("I10",), verdict="flag", confidence=0.85):
    return {
        "mdm": dict(zip(("problems", "data", "risk"), mdm)),
        "icd10": list(icd10),
        "findings": findings,
        "verdict": verdict,
        "confidence": confidence,
    }


MISSING_ELEMENT = {"type": "missing_required_element", "code": "M10.9", "severity": "high",
                   "why": "Gout only in history, not assessed.", "quote": "Past medical history of gout."}


def test_grounded_finding_flags_the_chart():
    r = agent.review_note(MockLLM(response([MISSING_ELEMENT])), NOTE, dataset="stress")
    assert r.verdict == "flag"
    assert r.recommended_em_level == "99214"  # moderate/low/moderate -> 99214 by our calculator
    assert r.recommended_icd10 == ["I10"]
    f = r.findings[0]
    assert (f.type, f.code, f.grounding, f.source) == ("missing_required_element", "M10.9", "grounded", "model")
    assert r.ungrounded_findings == 0 and r.warnings == []
    assert r.usage["total_tokens"] == 1220 and r.model == "mock-model" and r.dataset == "stress"


def test_clean_claim_passes():
    note = {**NOTE, "submitted_claim": {"em_level": "99214", "icd10_codes": ["I10"]}}
    r = agent.review_note(MockLLM(response([], verdict="pass")), note)
    assert r.verdict == "pass" and r.findings == []


def test_quotes_are_grounded_with_unicode_and_whitespace_folding():
    f = {**MISSING_ELEMENT, "quote": "past  medical history of gout"}
    r = agent.review_note(MockLLM(response([f])), NOTE)
    assert r.findings[0].grounding == "grounded"
    f = {**MISSING_ELEMENT, "type": "uncoded_chronic_condition", "code": "I10",
         "quote": "Home blood\u2011pressure readings running high."}  # non-breaking hyphen, as gpt-oss writes it
    unbilled_htn = {**NOTE, "submitted_claim": {"em_level": "99214", "icd10_codes": ["M10.9"]}}
    r = agent.review_note(MockLLM(response([f])), unbilled_htn)
    assert r.findings[0].grounding == "grounded"


def test_ungrounded_finding_is_marked_logged_and_does_not_flag(caplog):
    fake = {**MISSING_ELEMENT, "quote": "Gout flare treated with colchicine."}
    with caplog.at_level(logging.WARNING, logger="margin.agent"):
        r = agent.review_note(MockLLM(response([fake])), NOTE)
    assert r.findings[0].grounding == "ungrounded"
    assert r.ungrounded_findings == 1
    assert r.verdict == "pass" and r.model_verdict == "flag"
    assert any("ungrounded" in w for w in r.warnings)
    assert "ungrounded missing_required_element" in caplog.text


def test_unsupported_diagnosis_needs_no_quote():
    f = {"type": "unsupported_diagnosis", "code": "E55.9", "severity": "high", "why": "Not documented.", "quote": ""}
    note = {**NOTE, "submitted_claim": {"em_level": "99214", "icd10_codes": ["I10", "E55.9"]}}
    r = agent.review_note(MockLLM(response([f])), note)
    assert r.findings[0].grounding == "not_applicable"
    assert r.verdict == "flag"


def test_level_finding_consistent_with_calculator_is_kept():
    f = {"type": "em_level_too_high", "code": "99215", "severity": "high", "why": "Moderate MDM only.",
         "quote": "Increase lisinopril to 20 mg daily."}
    note = {**NOTE, "submitted_claim": {"em_level": "99215", "icd10_codes": ["I10"]}}
    r = agent.review_note(MockLLM(response([f])), note)
    assert [x.type for x in r.findings] == ["em_level_too_high"]
    assert r.findings[0].source == "model" and r.findings[0].grounding == "grounded"


def test_level_finding_confirmed_by_calculator_needs_no_quote():
    f = {"type": "em_level_too_high", "code": "99215", "severity": "high", "why": "Moderate MDM only.", "quote": ""}
    note = {**NOTE, "submitted_claim": {"em_level": "99215", "icd10_codes": ["I10"]}}
    r = agent.review_note(MockLLM(response([f])), note)
    assert r.findings[0].grounding == "not_applicable" and r.ungrounded_findings == 0
    assert r.verdict == "flag"


def test_level_finding_with_invented_quote_is_still_ungrounded():
    f = {"type": "em_level_too_high", "code": "99215", "severity": "high", "why": "x", "quote": "Admitted to the ICU."}
    note = {**NOTE, "submitted_claim": {"em_level": "99215", "icd10_codes": ["I10"]}}
    r = agent.review_note(MockLLM(response([f])), note)
    assert r.findings[0].grounding == "ungrounded"


def test_level_finding_contradicting_calculator_is_dropped():
    f = {"type": "em_level_too_low", "code": "99214", "severity": "medium", "why": "Should be 99215.",
         "quote": "Increase lisinopril to 20 mg daily."}
    note = {**NOTE, "submitted_claim": {"em_level": "99214", "icd10_codes": ["I10"]}}
    r = agent.review_note(MockLLM(response([f], verdict="flag")), note)  # MDM gives 99214 == billed
    assert r.findings == [] and r.verdict == "pass"
    assert any("dropped em_level_too_low" in w for w in r.warnings)


def test_missing_level_finding_is_derived_from_mdm():
    note = {**NOTE, "submitted_claim": {"em_level": "99212", "icd10_codes": ["I10"]}}
    r = agent.review_note(MockLLM(response([], verdict="pass")), note)
    f = r.findings[0]
    assert (f.type, f.code, f.source, f.grounding) == (IssueType.EM_LEVEL_TOO_LOW, "99212", "derived", "not_applicable")
    assert "99214" in f.explanation
    assert r.verdict == "flag"


@pytest.mark.parametrize(
    "finding, reason",
    [
        ({"type": "missing_required_element", "code": "E55.9", "why": "x", "quote": "Past medical history of gout."},
         "E55.9 is not on the claim"),
        ({"type": "unsupported_diagnosis", "code": "J45.909", "why": "x", "quote": ""}, "J45.909 is not on the claim"),
        ({"type": "uncoded_chronic_condition", "code": "I10", "why": "x", "quote": "Essential hypertension, uncontrolled."},
         "I10 is already billed"),
        ({"type": "unsupported_diagnosis", "code": None, "why": "x", "quote": ""}, "no ICD-10-CM code given"),
    ],
)
def test_code_findings_that_contradict_the_claim_are_dropped(finding, reason):
    r = agent.review_note(MockLLM(response([finding], verdict="flag")), NOTE)  # claim: I10, M10.9
    assert r.findings == [] and r.verdict == "pass"
    assert f"dropped {finding['type']}: {reason}" in r.warnings


def test_unexplained_code_differences_are_warned():
    r = agent.review_note(MockLLM(response([], verdict="pass")), NOTE)  # M10.9 billed, not recommended, no finding
    assert any("billed M10.9" in w for w in r.warnings)


def test_raw_model_output_is_kept_and_can_be_reprocessed_offline():
    raw = response([MISSING_ELEMENT])
    r = agent.review_note(MockLLM(raw), NOTE)
    assert r.model_output == raw
    again = agent.build_review(NOTE, r.model_output, {"provider": r.provider, "model": r.model, **r.usage})
    assert again.model_dump() == r.model_dump()


def test_call_is_tagged_for_the_call_log(tmp_path):
    log = tmp_path / "calls.jsonl"
    llm = MockLLM(response([MISSING_ELEMENT]))
    llm.call_log = log
    agent.review_note(llm, NOTE)
    agent.review_note(llm, NOTE, tag="eval:run1:syn-0001")
    tags = [json.loads(line)["tag"] for line in log.read_text(encoding="utf-8").splitlines()]
    assert tags == ["syn-0001", "eval:run1:syn-0001"]


def test_invalid_model_output_raises_agent_error():
    with pytest.raises(agent.AgentOutputError):
        agent.review_note(MockLLM({"verdict": "flag"}), NOTE)
    with pytest.raises(agent.AgentOutputError):
        agent.review_note(MockLLM(response([{"type": "invented_type", "why": "x"}])), NOTE)


def test_prompt_contains_note_and_claim_but_no_gold_label():
    llm = MockLLM(response([], verdict="pass"))
    note = {**NOTE, "label": {"correct_em_level": "SECRET"}, "issues": ["SECRET"]}
    agent.review_note(llm, note)
    system, user, max_tokens = llm.prompts[0]
    assert system == SYSTEM_PROMPT
    assert NOTE_TEXT.strip() in user and "E/M 99214" in user and "I10, M10.9" in user
    assert "SECRET" not in user
    assert max_tokens == agent.MAX_OUTPUT_TOKENS
    assert user == build_user_prompt(note)


def test_prompt_rules_for_quotes_and_history_only_conditions():
    assert 'Use "" for unsupported_diagnosis and level findings.' in SYSTEM_PROMPT
    assert "only in history and NOT billed is not a finding" in SYSTEM_PROMPT


def test_prompt_lists_exactly_the_five_issue_types():
    for t in IssueType.ALL:
        assert f"- {t}:" in SYSTEM_PROMPT
