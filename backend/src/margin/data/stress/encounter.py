"""Build a synthetic encounter: the problems addressed, history, and vitals.

An encounter is sampled from a visit archetype (minor complaint, acute visit,
chronic follow-up, ...) using a caller-supplied `random.Random`, so the same
seed always produces the same encounter. The gold E/M level is computed from
the encounter's own problems, data items, and plan risk.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Callable

from margin.data.stress import catalog
from margin.data.stress.catalog import HistoryOnlyDef, PlanOption, ProblemDef
from margin.data.mdm import MDMResult, ProblemKind, score


@dataclass(frozen=True)
class AddressedProblem:
    """A problem the clinician addressed, with the phrasing chosen for this note."""

    defn: ProblemDef
    hpi: str
    assessment: str
    plan: PlanOption


@dataclass
class Encounter:
    note_id: str
    archetype: str
    age: int
    sex: str
    allergies: str
    problems: list[AddressedProblem]  # primary problem first
    history_only: list[HistoryOnlyDef]
    vitals: dict[str, str] = field(default_factory=dict)

    def families(self) -> set[str]:
        return {p.defn.family for p in self.problems} | {h.family for h in self.history_only}

    def supported_codes(self) -> list[str]:
        return [p.defn.code for p in self.problems]

    def flu_high_risk(self) -> bool:
        """CDC higher-risk group for flu complications: age, or a listed condition in the note."""
        codes = {p.defn.code for p in self.problems} | {h.code for h in self.history_only}
        return self.age >= catalog.FLU_HIGH_RISK_AGE or bool(codes & catalog.FLU_HIGH_RISK_CODES)

    def problem_kind(self, defn: ProblemDef) -> str:
        """The MDM kind of a problem for this patient (only influenza depends on the patient)."""
        if defn.high_risk_kind is not None and self.flu_high_risk():
            return defn.high_risk_kind
        return defn.kind

    def mdm(self) -> MDMResult:
        kinds = [self.problem_kind(p.defn) for p in self.problems]
        data = [(d.kind, d.name) for p in self.problems for d in p.plan.data]
        risk = max(p.plan.risk for p in self.problems)
        return score(kinds, data, risk)


def _pick(rng: random.Random, pool: tuple[ProblemDef, ...], n: int, used: set[str]) -> list[ProblemDef]:
    """Pick n problems from pool with families not in `used` (updates `used`)."""
    picked: list[ProblemDef] = []
    candidates = [p for p in pool if p.family not in used]
    for _ in range(n):
        choice = rng.choice(candidates)
        picked.append(choice)
        used.add(choice.family)
        candidates = [p for p in candidates if p.family != choice.family]
    return picked


# Archetype name -> (sampling weight, problem picker, may add a comorbid chronic problem)
Picker = Callable[[random.Random, set[str]], list[ProblemDef]]
ARCHETYPES: dict[str, tuple[float, Picker, bool]] = {
    "minor_complaint": (0.15, lambda rng, used: _pick(rng, catalog.MINOR, 1, used), False),
    "acute_visit": (0.25, lambda rng, used: _pick(rng, catalog.ACUTE, 1, used), True),
    "chronic_followup": (0.15, lambda rng, used: _pick(rng, catalog.CHRONIC_STABLE, 1, used), False),
    "multi_chronic_followup": (
        0.15,
        lambda rng, used: _pick(rng, catalog.CHRONIC_STABLE, rng.choice([2, 3]), used),
        False,
    ),
    "chronic_exacerbation": (0.12, lambda rng, used: _pick(rng, catalog.CHRONIC_EXACERBATION, 1, used), True),
    "acute_systemic": (0.08, lambda rng, used: _pick(rng, catalog.ACUTE_SYSTEMIC, 1, used), True),
    "high_complexity": (0.10, lambda rng, used: _pick(rng, catalog.HIGH, 1, used), True),
}
COMORBID_PROBABILITY = 0.3

DEFAULT_VITALS: dict[str, tuple[float, float]] = {
    "sbp": (112, 134),
    "dbp": (68, 84),
    "hr": (62, 88),
    "temp": (97.8, 98.9),
    "rr": (14, 18),
    "spo2": (97, 99),
}
ALLERGIES = ("No known drug allergies", "No known drug allergies", "Sulfa drugs (rash)", "Codeine (nausea)")


def _vitals(rng: random.Random, defs: list[ProblemDef]) -> dict[str, str]:
    ranges = dict(DEFAULT_VITALS)
    # ProblemKind.ALL is ordered by severity; apply the most severe problem's vitals last.
    # Sorting by the most severe kind a problem can take keeps the order independent of the patient.
    for d in sorted(defs, key=lambda d: ProblemKind.ALL.index(d.most_severe_kind)):
        ranges.update(d.vitals)
    v = {k: rng.uniform(lo, hi) for k, (lo, hi) in ranges.items()}
    return {
        "bp": f"{round(v['sbp'])}/{round(v['dbp'])}",
        "hr": str(round(v["hr"])),
        "temp": f"{v['temp']:.1f}",
        "rr": str(round(v["rr"])),
        "spo2": str(round(v["spo2"])),
    }


def build_encounter(
    rng: random.Random,
    note_id: str,
    *,
    archetype: str | None = None,
    force_comorbid: bool = False,
    min_history: int = 0,
) -> Encounter:
    """Sample one encounter.

    force_comorbid: always add a stable chronic problem after the primary one
        (needed to inject an uncoded chronic condition).
    min_history: minimum number of history-only conditions (PMH + meds only).
    """
    if archetype is None:
        names = sorted(ARCHETYPES)
        archetype = rng.choices(names, weights=[ARCHETYPES[n][0] for n in names])[0]
    _, picker, comorbid_ok = ARCHETYPES[archetype]

    used: set[str] = set()
    defs = picker(rng, used)
    add_comorbid = force_comorbid or (comorbid_ok and rng.random() < COMORBID_PROBABILITY)
    if add_comorbid and not any(d.is_chronic for d in defs[1:]):
        defs += _pick(rng, catalog.CHRONIC_STABLE, 1, used)

    problems = [AddressedProblem(d, rng.choice(d.hpi), rng.choice(d.assessment), rng.choice(d.plans)) for d in defs]

    history_pool = [h for h in catalog.HISTORY_ONLY if h.family not in used]
    n_history = rng.randint(min_history, max(min_history, 2))
    history_only = rng.sample(history_pool, n_history)

    any_chronic = any(d.is_chronic for d in defs) or history_only
    age = rng.randint(42, 82) if any_chronic else rng.randint(19, 70)

    return Encounter(
        note_id=note_id,
        archetype=archetype,
        age=age,
        sex=rng.choice(["female", "male"]),
        allergies=rng.choice(ALLERGIES),
        problems=problems,
        history_only=history_only,
        vitals=_vitals(rng, defs),
    )


def mdm_label(result: MDMResult) -> dict[str, str]:
    return {
        "problems": result.problems.name.lower(),
        "data": result.data.name.lower(),
        "risk": result.risk.name.lower(),
    }

