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


def test_unknown_dataset_is_rejected():
    with pytest.raises(ValueError):
        dataset_dir("nope")
