"""Generate synthetic notes, submitted claims, and gold labels.

Every note starts with a correct claim: the gold E/M level and the codes for the
problems the note addresses. For a share of notes we then inject exactly one
error into the claim, so the right answer is known by construction.

Usage:
    uv run python -m margin.data.stress.generate --n 60 --seed 42
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

from margin.data.stress import catalog
from margin.data.stress.encounter import Encounter, build_encounter, mdm_label
from margin.data.mdm import EM_CODES
from margin.data.stress.render import render_note
from margin.data.schema import SCHEMA_VERSION, IssueType

CLEAN = "clean"
MAX_ATTEMPTS = 200
REPO_ROOT = Path(__file__).resolve().parents[5]
DEFAULT_OUT = REPO_ROOT / "data" / "stress"


def _desc(code: str) -> str:
    return catalog.DESCRIPTIONS[code]


def _sample_encounter(rng: random.Random, note_id: str, issue: str) -> Encounter:
    """Sample an encounter that the given issue can be injected into."""
    for _ in range(MAX_ATTEMPTS):
        enc = build_encounter(
            rng,
            note_id,
            force_comorbid=issue == IssueType.UNCODED_CHRONIC_CONDITION,
            min_history=1 if issue == IssueType.MISSING_REQUIRED_ELEMENT else 0,
        )
        level = enc.mdm().em_code
        if issue == IssueType.EM_LEVEL_TOO_HIGH and level == EM_CODES[-1]:
            continue  # can't bill above the top level
        if issue == IssueType.EM_LEVEL_TOO_LOW and level == EM_CODES[0]:
            continue  # can't bill below the lowest level
        return enc
    raise RuntimeError(f"could not sample an encounter for issue {issue!r}")


def _inject(rng: random.Random, enc: Encounter, issue: str) -> tuple[str, list[str], list[dict[str, Any]]]:
    """Return (billed level, billed codes, issues) for the encounter."""
    mdm = enc.mdm()
    gold_level = mdm.em_code
    level = gold_level
    codes = enc.supported_codes()
    issues: list[dict[str, Any]] = []
    m = mdm_label(mdm)
    mdm_text = f"MDM: problems {m['problems']}, data {m['data']}, risk {m['risk']}"

    if issue == CLEAN:
        pass

    elif issue == IssueType.EM_LEVEL_TOO_HIGH:
        level = EM_CODES[EM_CODES.index(gold_level) + 1]
        issues.append({
            "type": issue,
            "billed": level,
            "expected": gold_level,
            "description": f"Billed {level} but the documentation supports {gold_level} ({mdm_text}).",
        })

    elif issue == IssueType.EM_LEVEL_TOO_LOW:
        level = EM_CODES[EM_CODES.index(gold_level) - 1]
        issues.append({
            "type": issue,
            "billed": level,
            "expected": gold_level,
            "description": f"Billed {level} but the documentation supports {gold_level} ({mdm_text}); missed revenue.",
        })

    elif issue == IssueType.UNSUPPORTED_DIAGNOSIS:
        present = enc.families()
        pool = sorted(c for c, fam in catalog.FAMILY_BY_CODE.items() if fam not in present)
        code = rng.choice(pool)
        codes.insert(rng.randint(1, len(codes)), code)
        issues.append({
            "type": issue,
            "code": code,
            "description": f"{code} ({_desc(code)}) is billed but the condition is not documented anywhere in the note.",
        })

    elif issue == IssueType.UNCODED_CHRONIC_CONDITION:
        candidates = [p.defn.code for p in enc.problems[1:] if p.defn.is_chronic]
        code = rng.choice(candidates)
        codes.remove(code)
        issues.append({
            "type": issue,
            "code": code,
            "description": f"{code} ({_desc(code)}) is assessed and managed in the note but not billed.",
        })

    elif issue == IssueType.MISSING_REQUIRED_ELEMENT:
        hist = rng.choice(enc.history_only)
        codes.insert(rng.randint(1, len(codes)), hist.code)
        issues.append({
            "type": issue,
            "code": hist.code,
            "element": "assessment_and_plan",
            "description": (
                f"{hist.code} ({_desc(hist.code)}) is billed but appears only in the history and medication list; "
                "the note has no assessment or plan for it."
            ),
        })

    else:
        raise ValueError(f"unknown issue {issue!r}")

    return level, codes, issues


def make_example(rng: random.Random, note_id: str, issue: str, seed: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build one (note, label) pair with the given issue (or CLEAN)."""
    enc = _sample_encounter(rng, note_id, issue)
    level, codes, issues = _inject(rng, enc, issue)
    note = {
        "note_id": note_id,
        "schema_version": SCHEMA_VERSION,
        "source": {"dataset": "stress", "generator": "margin.data.stress", "seed": seed},
        "real_patient_data": False,
        "encounter_type": "office_visit_established",
        "patient": {"id": note_id.upper(), "age": enc.age, "sex": enc.sex},
        "note_text": render_note(enc),
        "submitted_claim": {"em_level": level, "icd10_codes": codes},
    }
    label = {
        "note_id": note_id,
        "schema_version": SCHEMA_VERSION,
        "correct_em_level": enc.mdm().em_code,
        "supported_icd10": enc.supported_codes(),
        "issues": issues,
        "mdm": mdm_label(enc.mdm()),
        "generator": {"seed": seed, "archetype": enc.archetype, "injected": issue},
    }
    return note, label


def issue_schedule(n: int, clean_fraction: float, rng: random.Random) -> list[str]:
    """Exact mix of clean notes and issue types, in shuffled order."""
    n_clean = round(n * clean_fraction)
    issues = [IssueType.ALL[i % len(IssueType.ALL)] for i in range(n - n_clean)]
    schedule = [CLEAN] * n_clean + issues
    rng.shuffle(schedule)
    return schedule


def generate_dataset(n: int = 60, seed: int = 42, clean_fraction: float = 0.4) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    rng = random.Random(seed)
    schedule = issue_schedule(n, clean_fraction, rng)
    width = max(4, len(str(n)))
    return [make_example(rng, f"syn-{i + 1:0{width}d}", issue, seed) for i, issue in enumerate(schedule)]


def write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic chart review data.")
    parser.add_argument("--n", type=int, default=60, help="number of notes")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--clean-fraction", type=float, default=0.4, help="share of notes with no injected issue")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory")
    args = parser.parse_args(argv)

    dataset = generate_dataset(args.n, args.seed, args.clean_fraction)
    write_jsonl(args.out / "notes.jsonl", [note for note, _ in dataset])
    write_jsonl(args.out / "labels.jsonl", [label for _, label in dataset])

    injected = Counter(label["generator"]["injected"] for _, label in dataset)
    levels = Counter(label["correct_em_level"] for _, label in dataset)
    print(f"Wrote {len(dataset)} notes to {args.out}")
    print("Injected:", dict(sorted(injected.items())))
    print("Gold levels:", dict(sorted(levels.items())))


if __name__ == "__main__":
    main()
