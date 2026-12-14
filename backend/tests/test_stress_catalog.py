import re

from margin.data.stress import catalog
from margin.data.mdm import DataKind, MDMLevel, ProblemKind

ICD10_RE = re.compile(r"^[A-Z][0-9][0-9A-Z](\.[0-9A-Z]{1,4})?$")


def test_problem_codes_are_icd10_shaped():
    for p in catalog.ALL_PROBLEMS:
        assert ICD10_RE.match(p.code), p.code
    for h in catalog.HISTORY_ONLY:
        assert ICD10_RE.match(h.code), h.code


def test_problem_definitions_are_complete():
    for p in catalog.ALL_PROBLEMS:
        assert p.kind in ProblemKind.ALL
        assert p.hpi and p.assessment and p.plans and p.chief_complaint
        for plan in p.plans:
            assert isinstance(plan.risk, MDMLevel)
            for item in plan.data:
                assert item.kind in DataKind.ALL
        if p.is_chronic:
            assert p.pmh and p.medication, f"{p.code} needs pmh and medication"


def test_a_code_always_maps_to_one_family_and_description():
    seen: dict[str, tuple[str, str]] = {}
    for p in catalog.ALL_PROBLEMS:
        pair = (p.family, p.description)
        assert seen.setdefault(p.code, pair) == pair, p.code
    for h in catalog.HISTORY_ONLY:
        pair = (h.family, h.description)
        assert seen.setdefault(h.code, pair) == pair, h.code


def test_note_text_never_contains_codes():
    """Codes must not leak into note text, or the review task becomes trivial."""
    all_codes = set(catalog.DESCRIPTIONS)
    for p in catalog.ALL_PROBLEMS:
        text = " ".join([*p.hpi, *p.assessment, *(o.text for o in p.plans), p.chief_complaint])
        for code in all_codes:
            assert code not in text, (p.code, code)


def test_ama_named_examples_are_acute_uncomplicated():
    # 2021 AMA E/M: acute, uncomplicated illness "may include cystitis, allergic rhinitis, or a simple sprain"
    from margin.data.stress import catalog

    kinds = {p.code: p.kind for p in catalog.ALL_PROBLEMS}
    for code in ("J30.2", "N39.0", "S93.401A"):
        assert kinds[code] == ProblemKind.ACUTE_UNCOMPLICATED, code
