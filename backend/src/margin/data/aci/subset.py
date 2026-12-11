"""A fixed, seeded subset of 50 ACI-Bench charts for fast iteration.

The subset is drawn once from all 207 source note IDs and frozen in
data/aci/eval_subset.json, so it never shifts as codings are drafted or the
code changes. Commands accept --eval-subset to work on just these charts.

Usage (regenerate the frozen list; normally never needed):
    uv run python -m margin.data.aci.subset
"""

from __future__ import annotations

import json
import random

from margin.data.aci.source import ACI_DIR, SOURCE_NOTES
from margin.data.jsonl import read_jsonl

EVAL_SUBSET_SIZE = 50
EVAL_SUBSET_SEED = 20261210
EVAL_SUBSET_PATH = ACI_DIR / "eval_subset.json"


def select_eval_subset(note_ids: list[str], size: int = EVAL_SUBSET_SIZE, seed: int = EVAL_SUBSET_SEED) -> list[str]:
    """Seeded sample of note IDs, returned sorted. Independent of input order."""
    pool = sorted(set(note_ids))
    if size > len(pool):
        raise ValueError(f"cannot pick {size} charts from {len(pool)}")
    return sorted(random.Random(seed).sample(pool, size))


def load_eval_subset() -> list[str]:
    if not EVAL_SUBSET_PATH.exists():
        raise FileNotFoundError(f"{EVAL_SUBSET_PATH} is missing; run: uv run python -m margin.data.aci.subset")
    return json.loads(EVAL_SUBSET_PATH.read_text(encoding="utf-8"))["note_ids"]


def main() -> None:
    ids = select_eval_subset([n["note_id"] for n in read_jsonl(SOURCE_NOTES)])
    payload = {"size": EVAL_SUBSET_SIZE, "seed": EVAL_SUBSET_SEED, "note_ids": ids}
    EVAL_SUBSET_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {len(ids)} chart IDs to {EVAL_SUBSET_PATH}")


if __name__ == "__main__":
    main()
