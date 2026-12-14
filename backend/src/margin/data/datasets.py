"""Registry of review datasets, so the agent and evals can run on any of them.

Every dataset directory holds the same two files in the shared schema:
notes.jsonl (note text + submitted claim) and labels.jsonl (gold answer).

    load_dataset("aci")     # headline benchmark: ACI-Bench expert-written notes
    load_dataset("stress")  # template-generated notes covering every error type
    load_dataset("aci", subset="eval")  # the fixed 50-chart ACI subset for fast iteration
    load_dataset("stress", subset="dev")  # stress dev half ("test" is the held-out half)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from margin.data.jsonl import read_jsonl
from margin.data.schema import DATASETS

REPO_ROOT = Path(__file__).resolve().parents[4]
DATA_DIR = REPO_ROOT / "data"


def dataset_dir(name: str) -> Path:
    if name not in DATASETS:
        raise ValueError(f"unknown dataset {name!r}; choose from {DATASETS}")
    return DATA_DIR / name


SUBSETS = {"aci": ("eval",), "stress": ("dev", "test")}


def load_dataset(name: str, subset: str | None = None) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Return (note, label) pairs for a dataset, joined on note_id, in file order.

    subset="eval" (aci) keeps the fixed 50-chart eval subset; "dev"/"test" (stress)
    keep one half of the frozen stratified split.
    """
    if subset is not None and subset not in SUBSETS.get(name, ()):
        raise ValueError(f"subset {subset!r} is not available for dataset {name!r}")
    d = dataset_dir(name)
    notes_path, labels_path = d / "notes.jsonl", d / "labels.jsonl"
    if not notes_path.exists() or not labels_path.exists():
        raise FileNotFoundError(f"dataset {name!r} has not been built yet (expected {notes_path} and {labels_path})")
    labels = {label["note_id"]: label for label in read_jsonl(labels_path)}
    notes = read_jsonl(notes_path)
    missing = [n["note_id"] for n in notes if n["note_id"] not in labels]
    if missing or len(labels) != len(notes):
        raise ValueError(f"dataset {name!r}: notes and labels do not match (unlabeled: {missing[:5]})")
    pairs = [(n, labels[n["note_id"]]) for n in notes]
    if subset == "eval":
        from margin.data.aci.subset import load_eval_subset  # local import: aci modules import this one

        keep = set(load_eval_subset())
        pairs = [(n, l) for n, l in pairs if n["note_id"] in keep]
    elif subset in ("dev", "test"):
        from margin.data.stress.split import load_split

        keep = set(load_split(subset))
        pairs = [(n, l) for n, l in pairs if n["note_id"] in keep]
    return pairs
