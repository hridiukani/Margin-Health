"""Stress dev/test split: stratified, seeded, frozen."""

import json

import pytest

from margin.data.jsonl import read_jsonl
from margin.data.stress import split as sp

LABELS = read_jsonl(sp.STRESS_DIR / "labels.jsonl")


def lab(note_id, issue_type=None):
    return {"note_id": note_id, "issues": [{"type": issue_type}] if issue_type else []}


def test_split_is_disjoint_complete_and_half():
    s = sp.make_split(LABELS)
    assert not set(s["dev"]) & set(s["test"])
    assert set(s["dev"]) | set(s["test"]) == {l["note_id"] for l in LABELS}
    assert len(s["dev"]) == len(s["test"]) == 30


def test_every_stratum_is_split_within_one():
    counts = sp.split_counts(LABELS, sp.make_split(LABELS))
    assert set(counts["dev"]) == set(counts["test"])
    for name in counts["dev"]:
        assert abs(counts["dev"][name] - counts["test"][name]) <= 1, name


def test_split_is_seeded_and_order_independent():
    assert sp.make_split(LABELS) == sp.make_split(list(reversed(LABELS)))
    assert sp.make_split(LABELS) != sp.make_split(LABELS, seed=1)


def test_odd_strata_alternate_the_extra_chart():
    labels = [lab(f"a{i}", "em_level_too_high") for i in range(3)] + [lab(f"b{i}", "em_level_too_low") for i in range(3)]
    s = sp.make_split(labels)
    assert len(s["dev"]) == len(s["test"]) == 3


def test_multi_issue_charts_are_rejected():
    with pytest.raises(ValueError, match="at most one issue"):
        sp.stratum({"note_id": "x", "issues": [{"type": "a"}, {"type": "b"}]})


def test_frozen_file_matches_the_generator():
    frozen = json.loads(sp.SPLIT_PATH.read_text(encoding="utf-8"))
    assert frozen["seed"] == sp.SPLIT_SEED
    s = sp.make_split(LABELS, seed=frozen["seed"])
    assert (frozen["dev"], frozen["test"]) == (s["dev"], s["test"])
    assert sp.load_split("test") == s["test"]
