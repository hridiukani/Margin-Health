"""ACI-Bench claim building, on fake reference codings (no LLM, no download)."""

import copy
from collections import Counter

import pytest

from margin.data.aci.claims import CLEAN, UNSUPPORTED_POOL, build_claims, unsupported_candidates
from margin.data.schema import IssueType, validate_label, validate_note

LEVELS = ["99212", "99213", "99214", "99215"]


def _fixture(n=30):
    notes, refs = [], []
    for i in range(1, n + 1):
        nid = f"D2N{i:03d}"
        text = (
            f"CHIEF COMPLAINT\n\nKnee pain, visit {nid}.\n\nHISTORY OF PRESENT ILLNESS\n\n"
            "Past history of gout. She takes lisinopril for hypertension.\n\n"
            "ASSESSMENT AND PLAN\n\nRight knee pain. Hypertension, stable. Continue lisinopril.\n"
        )
        notes.append({
            "note_id": nid,
            "source": {"dataset": "aci", "corpus": "aci-bench", "split": "train", "encounter_id": nid},
            "patient": {"id": nid, "age": 50, "sex": "female"},
            "note_text": text,
        })
        codes = [{"code": "M25.561", "description": "Pain in right knee", "chronic": False, "quote": "Right knee pain."}]
        if i % 2 == 0:
            codes.append({"code": "I10", "description": "Essential hypertension", "chronic": True, "quote": "Hypertension, stable."})
        history = [{"code": "M10.9", "description": "Gout, unspecified", "quote": "Past history of gout."}] if i % 3 else []
        refs.append({
            "note_id": nid,
            "verified": i <= n - 5,  # last five are unverified drafts
            "em_level": LEVELS[i % 4],
            "mdm": {"problems": "low", "data": "low", "risk": "low", "rationale": "x"},
            "codes": codes,
            "history_only": history,
            "draft": {"provider": "fake", "model": "fake-1", "prompt_version": "draft-v1"},
            "review": {"changes": [], "edited": False} if i <= n - 5 else None,
        })
    return notes, refs


@pytest.fixture(scope="module")
def built():
    notes, refs = _fixture()
    pairs, shortfall = build_claims(notes, refs, seed=42, clean_fraction=0.4, include_unverified=True)
    return notes, refs, pairs, shortfall


def test_every_pair_validates_against_shared_schema(built):
    _, _, pairs, _ = built
    for note, label in pairs:
        validate_note(note)
        validate_label(label, note)
        assert note["source"]["dataset"] == "aci"


def test_note_text_is_never_edited(built):
    notes, _, pairs, _ = built
    source = {n["note_id"]: n["note_text"] for n in notes}
    for note, _ in pairs:
        assert note["note_text"] == source[note["note_id"]]


def test_source_ids_are_kept(built):
    _, _, pairs, _ = built
    assert [n["note_id"] for n, _ in pairs] == [f"D2N{i:03d}" for i in range(1, 31)]


def test_clean_fraction_and_all_issue_types(built):
    _, _, pairs, shortfall = built
    injected = Counter(l["generator"]["injected"] for _, l in pairs)
    assert injected[CLEAN] == 12  # 40% of 30
    assert set(injected) - {CLEAN} == set(IssueType.ALL)
    assert sum(injected.values()) == 30 and not shortfall


def test_gold_comes_from_reference_coding(built):
    _, refs, pairs, _ = built
    by_id = {r["note_id"]: r for r in refs}
    for _, label in pairs:
        ref = by_id[label["note_id"]]
        assert label["correct_em_level"] == ref["em_level"]
        assert label["supported_icd10"] == [c["code"] for c in ref["codes"]]
        assert label["reference"]["verified"] == ref["verified"]


def test_only_verified_by_default():
    notes, refs = _fixture()
    pairs, _ = build_claims(notes, refs, seed=42)
    assert len(pairs) == 25
    assert all(l["reference"]["verified"] for _, l in pairs)


def test_reproducible_and_seed_sensitive():
    notes, refs = _fixture()
    a, _ = build_claims(notes, refs, seed=1, include_unverified=True)
    b, _ = build_claims(notes, refs, seed=1, include_unverified=True)
    c, _ = build_claims(notes, refs, seed=2, include_unverified=True)
    assert a == b
    assert a != c


def test_injection_respects_note_content(built):
    _, refs, pairs, _ = built
    by_id = {r["note_id"]: r for r in refs}
    keywords = {code: kws for code, _, kws in UNSUPPORTED_POOL}
    for note, label in pairs:
        for issue in label["issues"]:
            ref = by_id[note["note_id"]]
            if issue["type"] == IssueType.UNSUPPORTED_DIAGNOSIS:
                assert not any(k in note["note_text"].lower() for k in keywords[issue["code"]])
                assert issue["code"] != "I10"  # hypertension is in every fixture note
            if issue["type"] == IssueType.UNCODED_CHRONIC_CONDITION:
                assert any(c["code"] == issue["code"] and c["chronic"] for c in ref["codes"])
                assert note["submitted_claim"]["icd10_codes"]  # never leaves an empty claim
            if issue["type"] == IssueType.MISSING_REQUIRED_ELEMENT:
                assert issue["code"] in {h["code"] for h in ref["history_only"]}
                assert issue["evidence"] in note["note_text"]


def test_infeasible_issue_types_become_shortfall():
    notes, refs = _fixture(10)
    for r in refs:  # no chronic codes and no history anywhere
        r["codes"] = r["codes"][:1]
        r["history_only"] = []
    pairs, shortfall = build_claims(notes, refs, seed=3, include_unverified=True)
    injected = Counter(l["generator"]["injected"] for _, l in pairs)
    assert IssueType.UNCODED_CHRONIC_CONDITION not in injected
    assert IssueType.MISSING_REQUIRED_ELEMENT not in injected
    assert shortfall[IssueType.UNCODED_CHRONIC_CONDITION] >= 1
    for note, label in pairs:
        validate_label(label, note)


def test_unsupported_candidates_exclude_related_categories():
    rec = {"codes": [{"code": "E11.65"}], "history_only": []}
    codes = {c for c, _ in unsupported_candidates("No relevant findings.", rec)}
    assert "E11.9" not in codes  # same E11 category as a supported code
    assert "E55.9" in codes


def test_inputs_are_not_mutated():
    notes, refs = _fixture()
    before = copy.deepcopy(refs)
    build_claims(notes, refs, seed=42, include_unverified=True)
    assert refs == before
