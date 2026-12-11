import pytest

from margin.data.aci import subset
from margin.data.aci.source import SOURCE_NOTES
from margin.data.jsonl import read_jsonl


def test_selection_is_seeded_and_order_independent():
    ids = [f"D2N{i:03d}" for i in range(1, 208)]
    a = subset.select_eval_subset(ids)
    assert a == subset.select_eval_subset(list(reversed(ids)))
    assert a != subset.select_eval_subset(ids, seed=1)
    assert len(a) == 50 and len(set(a)) == 50 and a == sorted(a)


def test_cannot_pick_more_than_available():
    with pytest.raises(ValueError):
        subset.select_eval_subset(["D2N001"], size=2)


def test_frozen_subset_matches_source_and_seed():
    frozen = subset.load_eval_subset()
    source_ids = [n["note_id"] for n in read_jsonl(SOURCE_NOTES)]
    assert len(frozen) == 50 and set(frozen) <= set(source_ids)
    assert frozen == subset.select_eval_subset(source_ids)  # regenerating gives the same 50
