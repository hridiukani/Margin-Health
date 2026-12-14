"""The committed dataset files must load and validate against the shared schema."""

import pytest

from margin.data.datasets import dataset_dir, load_dataset
from margin.data.schema import DATASETS, validate_label, validate_note


@pytest.mark.parametrize("name", DATASETS)
def test_committed_dataset_validates(name):
    if not (dataset_dir(name) / "notes.jsonl").exists():
        pytest.skip(f"{name} dataset not built yet")
    pairs = load_dataset(name)
    assert pairs
    for note, label in pairs:
        validate_note(note)
        validate_label(label, note)
        assert note["source"]["dataset"] == name


def test_eval_subset_only_for_aci():
    with pytest.raises(ValueError):
        load_dataset("stress", subset="eval")
    with pytest.raises(ValueError):
        load_dataset("aci", subset="tiny")


def test_eval_subset_filters_aci(monkeypatch, tmp_path):
    import json

    from margin.data import datasets
    from margin.data.aci import subset

    (tmp_path / "aci").mkdir()
    rows = [{"note_id": f"D2N00{i}"} for i in range(1, 4)]
    for fname in ("notes.jsonl", "labels.jsonl"):
        (tmp_path / "aci" / fname).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    monkeypatch.setattr(datasets, "DATA_DIR", tmp_path)
    monkeypatch.setattr(subset, "load_eval_subset", lambda: ["D2N002"])
    assert [n["note_id"] for n, _ in load_dataset("aci", subset="eval")] == ["D2N002"]


def test_unknown_dataset_is_rejected():
    with pytest.raises(ValueError):
        dataset_dir("nope")


def test_stress_dev_and_test_halves():
    dev, test = load_dataset("stress", subset="dev"), load_dataset("stress", subset="test")
    assert len(dev) == len(test) == 30
    assert not {n["note_id"] for n, _ in dev} & {n["note_id"] for n, _ in test}
    with pytest.raises(ValueError):
        load_dataset("aci", subset="dev")
