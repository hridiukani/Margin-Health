"""Prompt versions: released text never changes, and the version is selectable and recorded."""

import hashlib
import json
from pathlib import Path

import pytest

from margin.agent import prompt
from margin.agent import review as agent
from tests.test_agent_review import NOTE, MockLLM, response

# The real lock file (the autouse fixture in conftest.py points prompt.PROMPT_LOCK at a copy).
REAL_LOCK = Path(prompt.__file__).with_name("prompt_lock.json")


def test_lock_covers_every_frozen_version():
    assert {"agent-v2", "agent-v3a", "agent-v3b", "agent-v3c", "agent-v3d"} <= set(json.loads(REAL_LOCK.read_text(encoding="utf-8")))


@pytest.mark.parametrize("version, digest", sorted(json.loads(REAL_LOCK.read_text(encoding="utf-8")).items()))
def test_prompts_used_by_a_run_are_frozen(version, digest):
    # Fails if a version's text changed after an eval run used it: add a new version instead.
    assert version in prompt.PROMPTS, f"{version} was used by a run but is gone from the registry"
    assert hashlib.sha256(prompt.PROMPTS[version].encode("utf-8")).hexdigest() == digest


def test_v3a_is_the_recovered_first_v3_wording():
    # The problem-rubric-only text used by the first agent-v3 dev run (commit 24233e7).
    assert prompt.prompt_fingerprint("agent-v3a") == "0f3c05ee"
    assert prompt.prompt_fingerprint("agent-v3b") == "9269076e"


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


def test_v3c_adds_only_the_history_rule_to_v3b():
    v3b, v3c = prompt.PROMPTS["agent-v3b"], prompt.PROMPTS["agent-v3c"]
    assert prompt.HISTORY_RULE in v3c and prompt.HISTORY_RULE not in v3b
    assert v3c.replace(prompt.HISTORY_RULE + "\n\n", "") == v3b


def test_v3d_adds_only_the_description_note_to_v3c():
    v3c, v3d = prompt.PROMPTS["agent-v3c"], prompt.PROMPTS["agent-v3d"]
    assert v3d.replace(prompt.CLAIM_DESCRIPTIONS_NOTE + "\n\n", "") == v3c != v3d


def test_v3d_user_prompt_lists_billed_codes_with_descriptions():
    note = {"note_text": " Cough for a week. ", "submitted_claim": {"em_level": "99213", "icd10_codes": ["J20.9", "ZZZ.99"]}}
    # The exact text is part of the frozen version: change it only in a new version.
    assert prompt.build_user_prompt(note, "agent-v3d") == (
        "<note>\nCough for a week.\n</note>\nSubmitted claim: E/M 99213\nICD-10-CM codes billed:\n"
        "- J20.9: Acute bronchitis, unspecified\n- ZZZ.99: (description not available)")


@pytest.mark.parametrize("version", [None, "agent-v2", "agent-v3a", "agent-v3b", "agent-v3c"])
def test_earlier_versions_keep_the_plain_claim_line(version):
    note = {"note_text": "Cough.", "submitted_claim": {"em_level": "99213", "icd10_codes": ["J20.9", "I10"]}}
    assert prompt.build_user_prompt(note, version) == (
        "<note>\nCough.\n</note>\nSubmitted claim: E/M 99213; ICD-10-CM J20.9, I10")


def test_v3d_review_makes_one_call_with_the_descriptions():
    llm = MockLLM(response([], verdict="pass"))
    agent.review_note(llm, NOTE, prompt_version="agent-v3d")
    assert len(llm.prompts) == 1
    assert llm.prompts[0][:2] == (prompt.PROMPTS["agent-v3d"], prompt.build_user_prompt(NOTE, "agent-v3d"))


def test_v3_risk_and_data_rules():
    assert "CONTINUING an existing prescription" in prompt.RISK_RUBRIC
    assert "prescription drug management = moderate" in prompt.RISK_RUBRIC
    assert "Give no credit for data that is not written in the note." in prompt.DATA_RUBRIC
    assert "count once together" in prompt.DATA_RUBRIC


def test_explicit_system_prompt_overrides_the_registry_text():
    llm = MockLLM(response([], verdict="pass"))
    r = agent.review_note(llm, NOTE, prompt_version="agent-v3a", system_prompt="SAVED RUN TEXT")
    assert llm.prompts[0][0] == "SAVED RUN TEXT" and r.prompt_version == "agent-v3a"


def test_starting_a_run_locks_its_version(isolated_prompt_lock, tmp_path, monkeypatch):
    from margin.evals import runner

    monkeypatch.setitem(prompt.PROMPTS, "agent-new", "NEW TEXT")
    runner.RunStore(runner.RunConfig("stress", None, "mock", "m", prompt_version="agent-new"), runs_dir=tmp_path).start()
    assert prompt.load_lock(isolated_prompt_lock)["agent-new"] == prompt.text_sha256("NEW TEXT")


def test_a_run_refuses_a_locked_version_whose_text_changed(tmp_path, monkeypatch):
    from margin.evals import runner

    monkeypatch.setitem(prompt.PROMPTS, "agent-v3a", prompt.PROMPTS["agent-v3a"] + " edited")
    with pytest.raises(ValueError, match="add a new version instead"):
        runner.RunStore(runner.RunConfig("stress", None, "mock", "m", prompt_version="agent-v3a"), runs_dir=tmp_path).start()
