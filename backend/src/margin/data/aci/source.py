"""Download ACI-Bench and extract its clinical notes, keeping the source IDs.

The raw CSVs come from a pinned commit of github.com/wyim/aci-bench, so the
extracted notes are reproducible. Raw files go in data/aci/raw/ (gitignored).
The extracted notes go in data/aci/source_notes.jsonl. Note text is kept
verbatim; the dialogues are dropped because Margin reviews notes, not transcripts.

Usage:
    uv run python -m margin.data.aci.source
"""

from __future__ import annotations

import argparse
import csv
import urllib.request
from pathlib import Path
from typing import Any

from margin.data.datasets import dataset_dir
from margin.data.jsonl import write_jsonl

REPO = "wyim/aci-bench"
PINNED_COMMIT = "b909b2bb9cf1d19de08df15cddde7bd0179665e4"
BASE_URL = f"https://raw.githubusercontent.com/{REPO}/{PINNED_COMMIT}/data/challenge_data"
LICENSE = "CC BY 4.0"
CITATION = (
    "Yim W, Fu Y, Ben Abacha A, Snider N, Lin T, Yetisgen M. ACI-BENCH: a Novel Ambient Clinical "
    "Intelligence Dataset for Benchmarking Automatic Visit Note Generation. Nature Scientific Data, 2023."
)

# Our split name -> ACI-Bench challenge_data file stem
SPLITS: dict[str, str] = {
    "train": "train",
    "valid": "valid",
    "test1": "clinicalnlp_taskB_test1",
    "test2": "clinicalnlp_taskC_test2",
    "test3": "clef_taskC_test3",
}

ACI_DIR = dataset_dir("aci")
RAW_DIR = ACI_DIR / "raw"
SOURCE_NOTES = ACI_DIR / "source_notes.jsonl"


def _raw_files() -> list[str]:
    return [f"{stem}{suffix}.csv" for stem in SPLITS.values() for suffix in ("", "_metadata")]


def download(raw_dir: Path = RAW_DIR, force: bool = False) -> None:
    """Fetch the pinned challenge_data CSVs (skips files already present)."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    for name in _raw_files():
        dest = raw_dir / name
        if dest.exists() and not force:
            continue
        with urllib.request.urlopen(f"{BASE_URL}/{name}", timeout=60) as resp:
            dest.write_bytes(resp.read())


def _read_csv(path: Path) -> list[dict[str, str]]:
    csv.field_size_limit(2**31 - 1)
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _age(value: str) -> int | None:
    value = value.strip()
    return int(value) if value.isdigit() else None


def load_notes(raw_dir: Path = RAW_DIR) -> list[dict[str, Any]]:
    """Return one record per encounter, ordered by encounter ID."""
    records: list[dict[str, Any]] = []
    for split, stem in SPLITS.items():
        meta = {m["encounter_id"]: m for m in _read_csv(raw_dir / f"{stem}_metadata.csv")}
        for row in _read_csv(raw_dir / f"{stem}.csv"):
            eid = row["encounter_id"].strip()
            m = meta.get(eid, {})
            records.append({
                "note_id": eid,
                "source": {
                    "dataset": "aci",
                    "corpus": "aci-bench",
                    "commit": PINNED_COMMIT,
                    "split": split,
                    "subset": row["dataset"].strip(),
                    "encounter_id": eid,
                    "license": LICENSE,
                },
                "patient": {
                    "id": eid,
                    "age": _age(m.get("patient_age", "")),
                    "sex": m.get("patient_gender", "").strip() or None,
                },
                "chief_complaint": m.get("cc", "").strip() or None,
                "note_text": row["note"],
            })
    ids = [r["note_id"] for r in records]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate encounter IDs across ACI-Bench splits")
    return sorted(records, key=lambda r: r["note_id"])


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Download ACI-Bench and extract its notes.")
    parser.add_argument("--force", action="store_true", help="re-download raw files")
    args = parser.parse_args(argv)
    download(force=args.force)
    notes = load_notes()
    write_jsonl(SOURCE_NOTES, notes)
    print(f"Wrote {len(notes)} ACI-Bench notes to {SOURCE_NOTES}")


if __name__ == "__main__":
    main()
