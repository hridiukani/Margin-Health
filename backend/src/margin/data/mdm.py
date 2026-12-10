"""E/M level from medical decision making (MDM), per the 2021 AMA office visit rules.

Established-patient office visits 99212-99215 are leveled by MDM (or total time;
we only use MDM). MDM has three elements, and the visit level is the highest
level at which at least two of the three are met. That is the median of the
three element levels.

This is a deliberately simplified model of the guidelines, but it is applied
consistently, so the gold level for every synthetic note is known by construction.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class MDMLevel(IntEnum):
    STRAIGHTFORWARD = 0
    LOW = 1
    MODERATE = 2
    HIGH = 3


EM_CODE_BY_LEVEL: dict[MDMLevel, str] = {
    MDMLevel.STRAIGHTFORWARD: "99212",
    MDMLevel.LOW: "99213",
    MDMLevel.MODERATE: "99214",
    MDMLevel.HIGH: "99215",
}
EM_CODES: tuple[str, ...] = tuple(EM_CODE_BY_LEVEL.values())


class ProblemKind:
    """Problem types from the 'number and complexity of problems addressed' table."""

    MINOR = "minor"  # self-limited or minor problem
    ACUTE_UNCOMPLICATED = "acute_uncomplicated"  # acute, uncomplicated illness or injury
    CHRONIC_STABLE = "chronic_stable"  # stable chronic illness
    ACUTE_SYSTEMIC = "acute_systemic"  # acute illness with systemic symptoms
    CHRONIC_EXACERBATION = "chronic_exacerbation"  # chronic illness with exacerbation/progression
    CHRONIC_SEVERE = "chronic_severe"  # chronic illness with severe exacerbation
    ACUTE_THREAT = "acute_threat"  # acute illness posing a threat to life or bodily function

    ALL = (
        MINOR,
        ACUTE_UNCOMPLICATED,
        CHRONIC_STABLE,
        ACUTE_SYSTEMIC,
        CHRONIC_EXACERBATION,
        CHRONIC_SEVERE,
        ACUTE_THREAT,
    )
    CHRONIC = (CHRONIC_STABLE, CHRONIC_EXACERBATION, CHRONIC_SEVERE)


class DataKind:
    """Items from the 'amount and complexity of data' table."""

    # Category 1: each unique item counts once.
    TEST_ORDERED = "test_ordered"
    TEST_REVIEWED = "test_reviewed"
    EXTERNAL_NOTES = "external_notes_reviewed"
    # Category 2
    INDEPENDENT_INTERPRETATION = "independent_interpretation"
    # Category 3
    EXTERNAL_DISCUSSION = "external_discussion"

    CATEGORY_1 = (TEST_ORDERED, TEST_REVIEWED, EXTERNAL_NOTES)
    ALL = (TEST_ORDERED, TEST_REVIEWED, EXTERNAL_NOTES, INDEPENDENT_INTERPRETATION, EXTERNAL_DISCUSSION)


def problems_level(kinds: list[str]) -> MDMLevel:
    """Level of the 'problems addressed' element."""
    for k in kinds:
        if k not in ProblemKind.ALL:
            raise ValueError(f"unknown problem kind: {k}")
    count = {k: kinds.count(k) for k in ProblemKind.ALL}
    if count[ProblemKind.CHRONIC_SEVERE] or count[ProblemKind.ACUTE_THREAT]:
        return MDMLevel.HIGH
    if (
        count[ProblemKind.CHRONIC_EXACERBATION]
        or count[ProblemKind.ACUTE_SYSTEMIC]
        or count[ProblemKind.CHRONIC_STABLE] >= 2
    ):
        return MDMLevel.MODERATE
    if (
        count[ProblemKind.CHRONIC_STABLE]
        or count[ProblemKind.ACUTE_UNCOMPLICATED]
        or count[ProblemKind.MINOR] >= 2
    ):
        return MDMLevel.LOW
    return MDMLevel.STRAIGHTFORWARD


def data_level(items: list[tuple[str, str]]) -> MDMLevel:
    """Level of the 'data reviewed and analyzed' element.

    `items` are (kind, unique_name) pairs. Category 1 counts unique names.
    """
    for kind, _ in items:
        if kind not in DataKind.ALL:
            raise ValueError(f"unknown data kind: {kind}")
    cat1 = len({name for kind, name in items if kind in DataKind.CATEGORY_1})
    cat2 = any(kind == DataKind.INDEPENDENT_INTERPRETATION for kind, _ in items)
    cat3 = any(kind == DataKind.EXTERNAL_DISCUSSION for kind, _ in items)
    categories_met = sum([cat1 >= 3, cat2, cat3])
    if categories_met >= 2:
        return MDMLevel.HIGH
    if categories_met == 1:
        return MDMLevel.MODERATE
    if cat1 >= 2:
        return MDMLevel.LOW
    return MDMLevel.STRAIGHTFORWARD


def mdm_level(problems: MDMLevel, data: MDMLevel, risk: MDMLevel) -> MDMLevel:
    """Overall MDM: the highest level met or exceeded by 2 of 3 elements."""
    return sorted([problems, data, risk])[1]


@dataclass(frozen=True)
class MDMResult:
    problems: MDMLevel
    data: MDMLevel
    risk: MDMLevel

    @property
    def level(self) -> MDMLevel:
        return mdm_level(self.problems, self.data, self.risk)

    @property
    def em_code(self) -> str:
        return EM_CODE_BY_LEVEL[self.level]


def score(problem_kinds: list[str], data_items: list[tuple[str, str]], risk: MDMLevel) -> MDMResult:
    return MDMResult(problems_level(problem_kinds), data_level(data_items), MDMLevel(risk))
