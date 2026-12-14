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
}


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


def test_v3_adds_the_problem_complexity_rubric_to_v2():
    v2, v3 = prompt.PROMPTS["agent-v2"], prompt.PROMPTS["agent-v3"]
    assert prompt.PROBLEMS_RUBRIC in v3 and prompt.PROBLEMS_RUBRIC not in v2
    assert v3.replace(prompt.PROBLEMS_RUBRIC + "\n\n", "") == v2  # nothing else changed
    for rule in ("1 stable chronic illness = low", "2 stable chronic illnesses = moderate",
                 "1 acute uncomplicated illness = low"):
        assert rule in prompt.PROBLEMS_RUBRIC
