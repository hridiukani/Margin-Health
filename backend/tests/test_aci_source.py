import csv

import pytest

from margin.data.aci import source


def _write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


@pytest.fixture
def raw_dir(tmp_path):
    """A tiny fake ACI-Bench challenge_data folder, one encounter per split."""
    for i, stem in enumerate(source.SPLITS.values(), start=1):
        eid = f"D2N{i:03d}"
        note = f"CHIEF COMPLAINT\n\nKnee pain.\n\nASSESSMENT AND PLAN\n\n• Knee pain, note {eid}.\n"
        _write_csv(tmp_path / f"{stem}.csv", [{"dataset": "aci", "encounter_id": eid, "dialogue": "[doctor] hi", "note": note}])
        _write_csv(
            tmp_path / f"{stem}_metadata.csv",
            [{"dataset": "aci", "encounter_id": eid, "patient_gender": "female ", "patient_age": "" if i == 2 else "55", "cc": "knee pain"}],
        )
    return tmp_path


def test_load_notes_keeps_source_ids_and_text(raw_dir):
    notes = source.load_notes(raw_dir)
    assert [n["note_id"] for n in notes] == [f"D2N{i:03d}" for i in range(1, 6)]
    first = notes[0]
    assert first["source"]["encounter_id"] == first["note_id"]
    assert first["source"]["split"] == "train"
    assert first["source"]["commit"] == source.PINNED_COMMIT
    assert first["note_text"].startswith("CHIEF COMPLAINT") and "•" in first["note_text"]
    assert "dialogue" not in first


def test_metadata_is_cleaned(raw_dir):
    notes = {n["note_id"]: n for n in source.load_notes(raw_dir)}
    assert notes["D2N001"]["patient"] == {"id": "D2N001", "age": 55, "sex": "female"}
    assert notes["D2N002"]["patient"]["age"] is None


def test_duplicate_ids_across_splits_are_rejected(raw_dir):
    stem = source.SPLITS["valid"]
    _write_csv(raw_dir / f"{stem}.csv", [{"dataset": "aci", "encounter_id": "D2N001", "dialogue": "", "note": "x"}])
    with pytest.raises(ValueError):
        source.load_notes(raw_dir)
