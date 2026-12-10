import pytest

from margin.data.mdm import (
    DataKind as D,
    MDMLevel as L,
    ProblemKind as P,
    data_level,
    mdm_level,
    problems_level,
    score,
)


@pytest.mark.parametrize(
    "kinds, expected",
    [
        ([P.MINOR], L.STRAIGHTFORWARD),
        ([P.MINOR, P.MINOR], L.LOW),
        ([P.ACUTE_UNCOMPLICATED], L.LOW),
        ([P.CHRONIC_STABLE], L.LOW),
        ([P.ACUTE_UNCOMPLICATED, P.CHRONIC_STABLE], L.LOW),
        ([P.CHRONIC_STABLE, P.CHRONIC_STABLE], L.MODERATE),
        ([P.CHRONIC_EXACERBATION], L.MODERATE),
        ([P.ACUTE_SYSTEMIC], L.MODERATE),
        ([P.CHRONIC_SEVERE], L.HIGH),
        ([P.ACUTE_THREAT, P.MINOR], L.HIGH),
    ],
)
def test_problems_level(kinds, expected):
    assert problems_level(kinds) == expected


@pytest.mark.parametrize(
    "items, expected",
    [
        ([], L.STRAIGHTFORWARD),
        ([(D.TEST_ORDERED, "cbc")], L.STRAIGHTFORWARD),
        ([(D.TEST_ORDERED, "cbc"), (D.TEST_ORDERED, "cbc")], L.STRAIGHTFORWARD),  # unique only
        ([(D.TEST_ORDERED, "cbc"), (D.TEST_REVIEWED, "a1c")], L.LOW),
        ([(D.TEST_ORDERED, "cbc"), (D.TEST_REVIEWED, "a1c"), (D.EXTERNAL_NOTES, "ed")], L.MODERATE),
        ([(D.INDEPENDENT_INTERPRETATION, "cxr")], L.MODERATE),
        ([(D.EXTERNAL_DISCUSSION, "cards")], L.MODERATE),
        ([(D.INDEPENDENT_INTERPRETATION, "cxr"), (D.EXTERNAL_DISCUSSION, "cards")], L.HIGH),
        (
            [(D.TEST_ORDERED, "a"), (D.TEST_ORDERED, "b"), (D.TEST_ORDERED, "c"), (D.EXTERNAL_DISCUSSION, "x")],
            L.HIGH,
        ),
    ],
)
def test_data_level(items, expected):
    assert data_level(items) == expected


def test_mdm_is_two_of_three():
    assert mdm_level(L.HIGH, L.STRAIGHTFORWARD, L.HIGH) == L.HIGH
    assert mdm_level(L.HIGH, L.STRAIGHTFORWARD, L.LOW) == L.LOW
    assert mdm_level(L.LOW, L.STRAIGHTFORWARD, L.MODERATE) == L.LOW


def test_score_maps_to_em_codes():
    assert score([P.MINOR], [], L.LOW).em_code == "99212"
    assert score([P.CHRONIC_STABLE], [], L.MODERATE).em_code == "99213"
    assert score([P.CHRONIC_STABLE, P.CHRONIC_STABLE], [], L.MODERATE).em_code == "99214"
    assert score([P.ACUTE_THREAT], [], L.HIGH).em_code == "99215"


def test_unknown_kinds_raise():
    with pytest.raises(ValueError):
        problems_level(["nonsense"])
    with pytest.raises(ValueError):
        data_level([("nonsense", "x")])
