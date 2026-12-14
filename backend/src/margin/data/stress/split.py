"""A fixed dev / held-out test split of the stress set, stratified by error type.

Each chart has at most one injected issue, so its stratum is that issue's type,
or "clean". Within each stratum the charts are shuffled with a fixed seed and
halved. When a stratum has an odd count, the extra chart alternates between dev
and test (strata in sorted order), so the two halves stay the same size.

The split is drawn once and frozen in data/stress/split.json. Prompt work uses
dev only; test is for reporting, so changes aren't tuned to it.

Usage (regenerate the frozen file; normally never needed):
    uv run python -m margin.data.stress.split
"""

from __future__ import annotations

import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from margin.data.jsonl import read_jsonl

STRESS_DIR = Path(__file__).resolve().parents[5] / "data" / "stress"
SPLIT_PATH = STRESS_DIR / "split.json"
SPLIT_SEED = 20261214
SPLITS = ("dev", "test")
CLEAN = "clean"


def stratum(label: dict[str, Any]) -> str:
    issues = label["issues"]
    if len(issues) > 1:
        raise ValueError(f"{label['note_id']}: stratified split assumes at most one issue per chart")
    return issues[0]["type"] if issues else CLEAN


def make_split(labels: list[dict[str, Any]], seed: int = SPLIT_SEED) -> dict[str, list[str]]:
    """Stratified half split. Independent of input order; returns sorted ID lists."""
    by_stratum: dict[str, list[str]] = defaultdict(list)
    for label in labels:
        by_stratum[stratum(label)].append(label["note_id"])
    rng = random.Random(seed)
    out: dict[str, list[str]] = {"dev": [], "test": []}
    extra_to = "dev"
    for name in sorted(by_stratum):
        ids = sorted(by_stratum[name])
        rng.shuffle(ids)
        n_dev = len(ids) // 2
        if len(ids) % 2:
            n_dev += extra_to == "dev"
            extra_to = "test" if extra_to == "dev" else "dev"
        out["dev"] += ids[:n_dev]
        out["test"] += ids[n_dev:]
    return {k: sorted(v) for k, v in out.items()}


def split_counts(labels: list[dict[str, Any]], split: dict[str, list[str]]) -> dict[str, dict[str, int]]:
    strata = {label["note_id"]: stratum(label) for label in labels}
    return {name: dict(sorted(Counter(strata[i] for i in ids).items())) for name, ids in split.items()}


def load_split(name: str) -> list[str]:
    if name not in SPLITS:
        raise ValueError(f"unknown split {name!r}; choose from {SPLITS}")
    if not SPLIT_PATH.exists():
        raise FileNotFoundError(f"{SPLIT_PATH} is missing; run: uv run python -m margin.data.stress.split")
    return json.loads(SPLIT_PATH.read_text(encoding="utf-8"))[name]


def main() -> None:
    labels = read_jsonl(STRESS_DIR / "labels.jsonl")
    split = make_split(labels)
    payload = {"seed": SPLIT_SEED, "stratified_by": "issue type (clean is its own stratum)",
               "counts": split_counts(labels, split), **split}
    SPLIT_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote dev ({len(split['dev'])}) and test ({len(split['test'])}) to {SPLIT_PATH}")
    for name, counts in payload["counts"].items():
        print(f"  {name}: {counts}")


if __name__ == "__main__":
    main()
