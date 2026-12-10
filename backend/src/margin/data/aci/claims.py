"""Build ACI-Bench submitted claims by injecting errors into the claim only.

The reference coding (gold) comes from reference_coding.jsonl. Each claim
starts as a copy of the gold coding; for about 60% of notes one error is then
injected into the claim. The note text is never edited. Output uses the shared
schema (margin.data.schema), so the agent and evals treat aci and stress alike.

By default only human-verified codings are used. --include-unverified uses
drafts too (marked reference.verified=false in the label), for development.

Usage:
    uv run python -m margin.data.aci.claims --seed 42
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from margin.data.aci.draft import REFERENCE_CODING
from margin.data.aci.source import ACI_DIR, SOURCE_NOTES
from margin.data.jsonl import read_jsonl, write_jsonl
from margin.data.mdm import EM_CODES
from margin.data.schema import SCHEMA_VERSION, IssueType

CLEAN = "clean"
NOTES_OUT = ACI_DIR / "notes.jsonl"
LABELS_OUT = ACI_DIR / "labels.jsonl"

# Candidate codes for "unsupported diagnosis". A code is only used if none of its
# keywords appear anywhere in the note, so the condition is truly undocumented.
UNSUPPORTED_POOL: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("E55.9", "Vitamin D deficiency, unspecified", ("vitamin d",)),
    ("G47.33", "Obstructive sleep apnea (adult) (pediatric)", ("apnea", "cpap", "snor")),
    ("M81.0", "Age-related osteoporosis without current pathological fracture", ("osteopor", "alendronate", "fosamax", "bone density")),
    ("K58.9", "Irritable bowel syndrome without diarrhea", ("irritable bowel", "ibs")),
    ("E03.9", "Hypothyroidism, unspecified", ("thyroid", "levothyroxine", "synthroid")),
    ("F41.1", "Generalized anxiety disorder", ("anxiety", "anxious")),
    ("J30.2", "Other seasonal allergic rhinitis", ("allerg", "rhinitis", "hay fever")),
    ("H61.21", "Impacted cerumen, right ear", ("cerumen", "ear wax", "earwax")),
    ("L60.0", "Ingrowing nail", ("ingrown", "nail")),
    ("E66.9", "Obesity, unspecified", ("obes", "bmi", "weight loss", "overweight")),
    ("M17.11", "Unilateral primary osteoarthritis, right knee", ("knee", "osteoarthritis", "arthritis")),
    ("K21.9", "Gastro-esophageal reflux disease without esophagitis", ("reflux", "gerd", "heartburn", "omeprazole", "pantoprazole", "prilosec", "protonix")),
    ("E78.5", "Hyperlipidemia, unspecified", ("cholesterol", "lipid", "statin", "hyperlipidemia")),
    ("I10", "Essential (primary) hypertension", ("hypertension", "blood pressure", "lisinopril", "amlodipine", "losartan")),
    ("E11.9", "Type 2 diabetes mellitus without complications", ("diabet", "a1c", "metformin", "insulin", "glucose", "sugar")),
    ("J45.909", "Unspecified asthma, uncomplicated", ("asthma", "albuterol", "inhaler", "wheez")),
    ("F32.A", "Depression, unspecified", ("depress", "sertraline", "zoloft", "mood")),
    ("N39.0", "Urinary tract infection, site not specified", ("urinary", "uti", "dysuria", "bladder")),
    ("G43.909", "Migraine, unspecified, not intractable, without status migrainosus", ("migraine", "headache")),
    ("L40.0", "Psoriasis vulgaris", ("psoria",)),
    ("L70.0", "Acne vulgaris", ("acne",)),
)


def _category(code: str) -> str:
    return code.split(".")[0]


def unsupported_candidates(note_text: str, rec: dict[str, Any]) -> list[tuple[str, str]]:
    """Codes from the pool that the note does not mention or relate to at all."""
    text = note_text.lower()
    present = {c["code"] for c in rec["codes"]} | {h["code"] for h in rec["history_only"]}
    categories = {_category(c) for c in present}
    return [
        (code, desc)
        for code, desc, keywords in UNSUPPORTED_POOL
        if code not in present and _category(code) not in categories and not any(k in text for k in keywords)
    ]


def feasible(issue: str, rec: dict[str, Any], note_text: str) -> bool:
    if issue == CLEAN:
        return True
    if issue == IssueType.EM_LEVEL_TOO_HIGH:
        return rec["em_level"] != EM_CODES[-1]
    if issue == IssueType.EM_LEVEL_TOO_LOW:
        return rec["em_level"] != EM_CODES[0]
    if issue == IssueType.UNSUPPORTED_DIAGNOSIS:
        return bool(unsupported_candidates(note_text, rec))
    if issue == IssueType.UNCODED_CHRONIC_CONDITION:
        return len(rec["codes"]) >= 2 and any(c.get("chronic") for c in rec["codes"])
    if issue == IssueType.MISSING_REQUIRED_ELEMENT:
        return bool(rec["history_only"])
    raise ValueError(f"unknown issue {issue!r}")


def assign_issues(
    records: list[dict[str, Any]], notes: dict[str, dict[str, Any]], clean_fraction: float, rng: random.Random
) -> tuple[dict[str, str], Counter[str]]:
    """Assign CLEAN or one issue type to every note.

    Target: round(n * clean_fraction) clean notes, the rest split evenly across
    issue types. Scarce issue types (fewest feasible notes) pick first. A slot
    that no remaining note can take is reported as a shortfall and that note
    stays clean.
    """
    ids = sorted(r["note_id"] for r in records)
    by_id = {r["note_id"]: r for r in records}
    n_issues = len(ids) - round(len(ids) * clean_fraction)
    wanted = Counter(IssueType.ALL[i % len(IssueType.ALL)] for i in range(n_issues))

    def candidates(issue: str, pool: set[str]) -> list[str]:
        return sorted(i for i in pool if feasible(issue, by_id[i], notes[i]["note_text"]))

    unassigned = set(ids)
    assignment: dict[str, str] = {}
    shortfall: Counter[str] = Counter()
    for issue in sorted(wanted, key=lambda t: (len(candidates(t, unassigned)), t)):
        pool = candidates(issue, unassigned)
        rng.shuffle(pool)
        chosen = pool[: wanted[issue]]
        shortfall[issue] = wanted[issue] - len(chosen)
        for note_id in chosen:
            assignment[note_id] = issue
            unassigned.discard(note_id)
    for note_id in unassigned:
        assignment[note_id] = CLEAN
    return assignment, +shortfall


def inject(rng: random.Random, rec: dict[str, Any], note_text: str, issue: str) -> tuple[str, list[str], list[dict[str, Any]]]:
    """Return (billed level, billed codes, issues) for one note."""
    gold = rec["em_level"]
    level = gold
    codes = [c["code"] for c in rec["codes"]]
    issues: list[dict[str, Any]] = []
    m = rec["mdm"]
    mdm_text = f"MDM: problems {m['problems']}, data {m['data']}, risk {m['risk']}"

    if issue == CLEAN:
        pass
    elif issue == IssueType.EM_LEVEL_TOO_HIGH:
        level = EM_CODES[EM_CODES.index(gold) + 1]
        issues.append({"type": issue, "billed": level, "expected": gold,
                       "description": f"Billed {level} but the documentation supports {gold} ({mdm_text})."})
    elif issue == IssueType.EM_LEVEL_TOO_LOW:
        level = EM_CODES[EM_CODES.index(gold) - 1]
        issues.append({"type": issue, "billed": level, "expected": gold,
                       "description": f"Billed {level} but the documentation supports {gold} ({mdm_text}); missed revenue."})
    elif issue == IssueType.UNSUPPORTED_DIAGNOSIS:
        code, desc = rng.choice(unsupported_candidates(note_text, rec))
        codes.insert(rng.randint(1, len(codes)), code)
        issues.append({"type": issue, "code": code,
                       "description": f"{code} ({desc}) is billed but the condition is not documented anywhere in the note."})
    elif issue == IssueType.UNCODED_CHRONIC_CONDITION:
        chosen = rng.choice([c for c in rec["codes"] if c.get("chronic")])
        codes.remove(chosen["code"])
        issues.append({"type": issue, "code": chosen["code"], "evidence": chosen["quote"],
                       "description": f"{chosen['code']} ({chosen['description']}) is assessed in the note but not billed."})
    elif issue == IssueType.MISSING_REQUIRED_ELEMENT:
        hist = rng.choice(rec["history_only"])
        codes.insert(rng.randint(1, len(codes)), hist["code"])
        issues.append({"type": issue, "code": hist["code"], "element": "assessment_and_plan", "evidence": hist["quote"],
                       "description": (f"{hist['code']} ({hist['description']}) is billed but is only mentioned in the history; "
                                       "the note has no assessment or plan for it.")})
    else:
        raise ValueError(f"unknown issue {issue!r}")
    return level, codes, issues


def build_claims(
    notes: list[dict[str, Any]],
    references: list[dict[str, Any]],
    *,
    seed: int = 42,
    clean_fraction: float = 0.4,
    include_unverified: bool = False,
) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], Counter[str]]:
    """Return ((note, label) pairs ordered by note_id, shortfall per issue type)."""
    notes_by_id = {n["note_id"]: n for n in notes}
    records = sorted(
        (r for r in references if (r["verified"] or include_unverified) and r["note_id"] in notes_by_id),
        key=lambda r: r["note_id"],
    )
    rng = random.Random(seed)
    assignment, shortfall = assign_issues(records, notes_by_id, clean_fraction, rng)

    pairs = []
    for rec in records:
        src = notes_by_id[rec["note_id"]]
        issue = assignment[rec["note_id"]]
        level, codes, issues = inject(rng, rec, src["note_text"], issue)
        draft = rec.get("draft") or {}
        note = {
            "note_id": rec["note_id"],
            "schema_version": SCHEMA_VERSION,
            "source": src["source"],
            "real_patient_data": False,
            "encounter_type": "office_visit_established",
            "patient": src["patient"],
            "note_text": src["note_text"],  # verbatim, never edited
            "submitted_claim": {"em_level": level, "icd10_codes": codes},
        }
        label = {
            "note_id": rec["note_id"],
            "schema_version": SCHEMA_VERSION,
            "correct_em_level": rec["em_level"],
            "supported_icd10": [c["code"] for c in rec["codes"]],
            "issues": issues,
            "mdm": {k: rec["mdm"][k] for k in ("problems", "data", "risk")},
            "generator": {"seed": seed, "injected": issue},
            "reference": {
                "verified": rec["verified"],
                "edited_in_review": bool((rec.get("review") or {}).get("edited")),
                "drafted_by": f"{draft.get('provider')}/{draft.get('model')}",
                "prompt_version": draft.get("prompt_version"),
            },
        }
        pairs.append((note, label))
    return pairs, shortfall


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build ACI-Bench submitted claims with injected errors.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--clean-fraction", type=float, default=0.4)
    parser.add_argument("--include-unverified", action="store_true", help="also use unverified LLM drafts")
    parser.add_argument("--out", type=Path, default=ACI_DIR)
    args = parser.parse_args(argv)

    if not REFERENCE_CODING.exists():
        sys.exit("No reference codings yet. Run margin.data.aci.draft, then margin.data.aci.review.")
    pairs, shortfall = build_claims(
        read_jsonl(SOURCE_NOTES), read_jsonl(REFERENCE_CODING),
        seed=args.seed, clean_fraction=args.clean_fraction, include_unverified=args.include_unverified,
    )
    if not pairs:
        sys.exit("No usable codings (verify some with margin.data.aci.review, or pass --include-unverified).")
    write_jsonl(args.out / "notes.jsonl", [n for n, _ in pairs])
    write_jsonl(args.out / "labels.jsonl", [l for _, l in pairs])
    injected = Counter(l["generator"]["injected"] for _, l in pairs)
    verified = sum(l["reference"]["verified"] for _, l in pairs)
    print(f"Wrote {len(pairs)} claims to {args.out} ({verified} with verified reference codings)")
    print("Injected:", dict(sorted(injected.items())))
    if shortfall:
        print("Shortfall (not enough eligible notes):", dict(shortfall))


if __name__ == "__main__":
    main()
