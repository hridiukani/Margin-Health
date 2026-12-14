"""Prompt versions: released text never changes, and the version is selectable and recorded."""

import hashlib

import pytest

from margin.agent import prompt
from margin.agent import review as agent
from tests.test_agent_review import NOTE, MockLLM, response

# sha256 of each released system prompt. A change here means a released prompt was
# edited: add a new version instead.
RELEASED = {
    "agent-v2": "3fbfdd4e59f5ac4f5ff7869f23714d25bcbf02f5469ab1aafc2d043cd684d100",
    "agent-v3a": "0f3c05ee8833f47b0257fbeb50074b0ae71a82c76dc74d427308ab5909640b40",
    "agent-v3b": "9269076e0e902da7572c18344e8e28e0309ecec77c625bdf151f592eb6cb9bd6",
}


def test_v3a_is_the_recovered_first_v3_wording():
    # The problem-rubric-only text used by the first agent-v3 dev run (commit 24233e7).
    assert prompt.prompt_fingerprint("agent-v3a") == "0f3c05ee"
    assert prompt.prompt_fingerprint("agent-v3b") == "9269076e"


@pytest.mark.parametrize("version, digest", sorted(RELEASED.items()))
def test_released_prompts_are_frozen(version, digest):
    assert hashlib.sha256(prompt.PROMPTS[version].encode("utf-8")).hexdigest() == digest


def test_every_prompt_keeps_the_shared_rules_and_output_format():
    for version, text in prompt.PROMPTS.items():
        assert prompt.MDM_RULES in text and prompt.ICD10_RULES in text, version
        assert text.rstrip().endswith('"confidence":0.0}'), version


def test_review_uses_and_records_the_chosen_version(monkeypatch):
    monkeypatch.setitem(prompt.PROMPTS, "agent-test", "TEST SYSTEM PROMPT")
    llm = MockLLM(response([], verdict="pass"))
    default = agent.review_note(llm, NOTE)
    chosen = agent.review_note(llm, NOTE, prompt_version="agent-test")
    assert llm.prompts[0][0] == prompt.PROMPTS[prompt.DEFAULT_PROMPT_VERSION]
    assert llm.prompts[1][0] == "TEST SYSTEM PROMPT"
    assert default.prompt_version == prompt.DEFAULT_PROMPT_VERSION and chosen.prompt_version == "agent-test"


def test_unknown_version_is_rejected():
    with pytest.raises(ValueError, match="unknown prompt version"):
        prompt.get_prompt("agent-v99")


def test_fingerprint_tracks_the_text(monkeypatch):
    assert len(prompt.prompt_fingerprint("agent-v2")) == 8
    monkeypatch.setitem(prompt.PROMPTS, "agent-test", prompt.PROMPTS["agent-v2"] + " ")
    assert prompt.prompt_fingerprint("agent-test") != prompt.prompt_fingerprint("agent-v2")


def test_v3a_adds_only_the_problem_rubric_to_v2():
    v2, v3a = prompt.PROMPTS["agent-v2"], prompt.PROMPTS["agent-v3a"]
    assert v3a.replace(prompt.PROBLEMS_RUBRIC + "\n\n", "") == v2


def test_v3b_adds_only_the_mdm_rubrics_to_v2():
    v2, v3 = prompt.PROMPTS["agent-v2"], prompt.PROMPTS["agent-v3b"]
    rubrics = (prompt.PROBLEMS_RUBRIC, prompt.DATA_RUBRIC, prompt.RISK_RUBRIC)
    for r in rubrics:
        assert r in v3 and r not in v2
    stripped = v3
    for r in rubrics:
        stripped = stripped.replace(r + "\n\n", "")
    assert stripped == v2  # nothing else changed
    for rule in ("1 stable chronic illness = low", "2 stable chronic illnesses = moderate",
                 "1 acute uncomplicated illness = low"):
        assert rule in prompt.PROBLEMS_RUBRIC


def test_v3_risk_and_data_rules():
    assert "CONTINUING an existing prescription" in prompt.RISK_RUBRIC
    assert "prescription drug management = moderate" in prompt.RISK_RUBRIC
    assert "Give no credit for data that is not written in the note." in prompt.DATA_RUBRIC
    assert "count once together" in prompt.DATA_RUBRIC


def test_explicit_system_prompt_overrides_the_registry_text():
    llm = MockLLM(response([], verdict="pass"))
    r = agent.review_note(llm, NOTE, prompt_version="agent-v3a", system_prompt="SAVED RUN TEXT")
    assert llm.prompts[0][0] == "SAVED RUN TEXT" and r.prompt_version == "agent-v3a"
