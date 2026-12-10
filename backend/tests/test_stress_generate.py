import copy
import re

import pytest

from margin.data.stress import catalog
from margin.data.jsonl import read_jsonl
from margin.data.stress.generate import CLEAN, generate_dataset, main
from margin.data.mdm import EM_CODE_BY_LEVEL, MDMLevel, mdm_level
from margin.data.schema import IssueType, ValidationError, validate_label, validate_note

N = 60


@pytest.fixture(scope="module")
def dataset():
    return generate_dataset(n=N, seed=42, clean_fraction=0.4)


def _ap_section(note_text: str) -> str:
    return note_text.split("ASSESSMENT AND PLAN", 1)[1]


def _history_section(note_text: str) -> str:
    return note_text.split("OBJECTIVE", 1)[0]


# --- labels are well formed ------------------------------------------------


def test_every_note_and_label_validates(dataset):
    for note, label in dataset:
        validate_note(note)
        validate_label(label, note)


def test_note_ids_are_unique_and_aligned(dataset):
    ids = [note["note_id"] for note, _ in dataset]
    assert len(set(ids)) == N
    assert all(note["note_id"] == label["note_id"] for note, label in dataset)


def test_clean_and_issue_mix(dataset):
    clean = [label for _, label in dataset if not label["issues"]]
    assert len(clean) == 24  # 40% of 60
    types = {i["type"] for _, label in dataset for i in label["issues"]}
    assert types == set(IssueType.ALL)


def test_at_most_one_issue_per_note(dataset):
    assert all(len(label["issues"]) <= 1 for _, label in dataset)


def test_clean_notes_have_a_correct_claim(dataset):
    for note, label in dataset:
        if label["generator"]["injected"] == CLEAN:
            assert note["submitted_claim"]["em_level"] == label["correct_em_level"]
            assert note["submitted_claim"]["icd10_codes"] == label["supported_icd10"]


def test_gold_level_matches_mdm_breakdown(dataset):
    for _, label in dataset:
        m = {k: MDMLevel[v.upper()] for k, v in label["mdm"].items()}
        assert EM_CODE_BY_LEVEL[mdm_level(m["problems"], m["data"], m["risk"])] == label["correct_em_level"]


def test_level_issues_are_one_level_off(dataset):
    order = list(EM_CODE_BY_LEVEL.values())
    for _, label in dataset:
        for issue in label["issues"]:
            if issue["type"] in IssueType.LEVEL_ISSUES:
                assert abs(order.index(issue["billed"]) - order.index(issue["expected"])) == 1


# --- injected issues are real in the note text ------------------------------


def test_codes_never_appear_in_note_text(dataset):
    all_codes = set(catalog.DESCRIPTIONS)
    for note, _ in dataset:
        tokens = set(re.findall(r"[A-Z][0-9][0-9A-Z](?:\.[0-9A-Z]+)?", note["note_text"]))
        assert not tokens & all_codes, note["note_id"]


def test_unsupported_diagnosis_is_not_mentioned(dataset):
    for note, label in dataset:
        for issue in label["issues"]:
            if issue["type"] != IssueType.UNSUPPORTED_DIAGNOSIS:
                continue
            text = note["note_text"].lower()
            phrases = [h.pmh for h in catalog.HISTORY_ONLY if h.code == issue["code"]]
            phrases += [a for p in catalog.ALL_PROBLEMS if p.code == issue["code"] for a in p.assessment]
            assert phrases
            for phrase in phrases:
                assert phrase.lower() not in text, (note["note_id"], phrase)


def test_missing_element_code_is_only_in_history(dataset):
    found = 0
    for note, label in dataset:
        for issue in label["issues"]:
            if issue["type"] != IssueType.MISSING_REQUIRED_ELEMENT:
                continue
            found += 1
            hist = next(h for h in catalog.HISTORY_ONLY if h.code == issue["code"])
            assert hist.pmh in _history_section(note["note_text"])
            assert hist.pmh.lower() not in _ap_section(note["note_text"]).lower()
    assert found


def test_uncoded_chronic_condition_is_assessed_in_note(dataset):
    found = 0
    for note, label in dataset:
        for issue in label["issues"]:
            if issue["type"] != IssueType.UNCODED_CHRONIC_CONDITION:
                continue
            found += 1
            defs = [p for p in catalog.ALL_PROBLEMS if p.code == issue["code"]]
            assert all(d.is_chronic for d in defs)
            ap = _ap_section(note["note_text"])
            assert any(a in ap for d in defs for a in d.assessment), note["note_id"]
            assert issue["code"] not in note["submitted_claim"]["icd10_codes"]
    assert found


# --- reproducibility -------------------------------------------------------


def test_same_seed_is_reproducible():
    assert generate_dataset(n=20, seed=7) == generate_dataset(n=20, seed=7)


def test_different_seeds_differ():
    assert generate_dataset(n=20, seed=7) != generate_dataset(n=20, seed=8)


def test_cli_writes_matching_jsonl(tmp_path, dataset):
    main(["--n", str(N), "--seed", "42", "--out", str(tmp_path)])
    notes = read_jsonl(tmp_path / "notes.jsonl")
    labels = read_jsonl(tmp_path / "labels.jsonl")
    assert notes == [n for n, _ in dataset]
    assert labels == [l for _, l in dataset]


# --- the validator catches malformed labels --------------------------------


def _first(dataset, injected):
    return next((copy.deepcopy(n), copy.deepcopy(l)) for n, l in dataset if l["generator"]["injected"] == injected)


def test_validator_rejects_bad_em_level(dataset):
    note, label = _first(dataset, CLEAN)
    label["correct_em_level"] = "99211"
    with pytest.raises(ValidationError):
        validate_label(label)


def test_validator_rejects_malformed_code(dataset):
    note, label = _first(dataset, CLEAN)
    label["supported_icd10"].append("not-a-code")
    with pytest.raises(ValidationError):
        validate_label(label)


def test_validator_rejects_unknown_issue_type(dataset):
    note, label = _first(dataset, CLEAN)
    label["issues"].append({"type": "made_up", "description": "x"})
    with pytest.raises(ValidationError):
        validate_label(label)


def test_validator_rejects_unflagged_claim_difference(dataset):
    note, label = _first(dataset, IssueType.UNSUPPORTED_DIAGNOSIS)
    label["issues"] = []  # claim still has the extra code, but nothing flags it
    with pytest.raises(ValidationError):
        validate_label(label, note)


def test_validator_rejects_unflagged_level_mismatch(dataset):
    note, label = _first(dataset, CLEAN)
    note["submitted_claim"]["em_level"] = "99215" if label["correct_em_level"] != "99215" else "99212"
    with pytest.raises(ValidationError):
        validate_label(label, note)
