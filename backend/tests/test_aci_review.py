"""Scripted review sessions against the review CLI."""

import pytest

from margin.data.aci.review import Reviewer
from margin.data.jsonl import read_jsonl

NOTE = "ASSESSMENT AND PLAN\n\nHypertension. Increase lisinopril.\nType 2 diabetes. Continue metformin.\nHistory of gout.\n"


def _record(note_id="D2N001"):
    return {
        "note_id": note_id,
        "verified": False,
        "em_level": "99213",
        "mdm": {"problems": "low", "data": "straightforward", "risk": "moderate", "rationale": ""},
        "codes": [{"code": "I10", "description": "Essential hypertension", "chronic": True,
                   "quote": "Increase lisinopril.", "quote_found": True}],
        "history_only": [],
        "draft": {"em_level": "99213", "codes": ["I10"], "history_only": [], "warnings": []},
        "review": None,
    }


@pytest.fixture
def session(tmp_path):
    def run(inputs, records=None, note_id=None):
        records = records or [_record()]
        notes = [{"note_id": r["note_id"], "note_text": NOTE} for r in records]
        path = tmp_path / "rc.jsonl"
        script = iter(inputs)
        out: list[str] = []
        Reviewer(notes, records, path, ask=lambda _: next(script), say=out.append).run(note_id)
        return read_jsonl(path), "\n".join(out)

    return run


def test_verify_as_is(session):
    saved, out = session(["v"])
    assert saved[0]["verified"] is True
    assert saved[0]["review"] == {"changes": [], "edited": False}
    assert "Hypertension" in out  # the note was shown


def test_fix_then_verify(session):
    saved, _ = session([
        "a", "e119", "Type 2 diabetes mellitus without complications", "y", "Continue metformin.",  # add code
        "l", "m", "", "",  # problems -> moderate, keep data and risk
        "h", "M10.9", "Gout, unspecified", "History of gout.",  # add history-only
        "v",
    ])
    rec = saved[0]
    assert rec["verified"] is True
    assert [c["code"] for c in rec["codes"]] == ["I10", "E11.9"]
    assert rec["codes"][1]["chronic"] is True and rec["codes"][1]["quote_found"] is True
    assert rec["em_level"] == "99214" and rec["mdm"]["problems"] == "moderate"
    assert rec["history_only"][0]["code"] == "M10.9"
    assert rec["review"]["edited"] is True
    assert [c["action"] for c in rec["review"]["changes"]] == ["add_code", "set_mdm", "add_history_only"]
    assert rec["draft"]["codes"] == ["I10"]  # original draft kept for agreement stats


def test_change_log_records_every_edit(session):
    saved, _ = session(["c", "1", "q", "1", "Hypertension.", "v"])
    actions = [c["action"] for c in saved[0]["review"]["changes"]]
    assert actions == ["toggle_chronic", "edit_quote"]
    assert saved[0]["codes"][0]["chronic"] is False


def test_quote_not_in_note_needs_confirmation(session):
    saved, _ = session(["q", "1", "made up quote", "n", "v"])
    assert saved[0]["codes"][0]["quote"] == "Increase lisinopril."  # unchanged


def test_cannot_verify_without_codes(session):
    saved, out = session(["d", "1", "v", "s"])
    assert saved[0]["verified"] is False
    assert saved[0]["codes"] == []
    assert "at least one diagnosis code" in out


def test_edits_are_saved_even_when_quitting_unverified(session):
    saved, _ = session(["d", "1", "!quit"])
    assert saved[0]["codes"] == [] and saved[0]["verified"] is False


def test_queue_skips_verified_and_next_moves_on(session):
    done = _record("D2N001")
    done["verified"] = True
    saved, out = session(["n", "v"], records=[done, _record("D2N002"), _record("D2N003")])
    assert [r["verified"] for r in saved] == [True, False, True]
    assert "D2N001  (split" not in out  # verified notes are not queued
    assert "D2N002  (split" in out and "D2N003  (split" in out


def test_queue_can_be_limited_to_a_subset(tmp_path):
    records = [_record("D2N001"), _record("D2N002"), _record("D2N003")]
    notes = [{"note_id": r["note_id"], "note_text": NOTE} for r in records]
    out: list[str] = []
    script = iter(["v"])
    Reviewer(notes, records, tmp_path / "rc.jsonl", ask=lambda _: next(script), say=out.append).run(only={"D2N002"})
    assert [r["verified"] for r in records] == [False, True, False]


def test_invalid_inputs_do_not_crash(session):
    saved, out = session(["zz", "a", "not-a-code", "d", "9", "l", "x", "v"])
    assert saved[0]["verified"] is True
    assert "Unknown choice" in out and "not a valid ICD-10-CM code" in out and "Not a valid number" in out


def test_code_missing_from_the_official_list_is_flagged(session):
    rec = _record()
    rec["codes"][0].update(code="R51", description="Headache")
    _, out = session(["s"], [rec])
    assert "!! R51 is not in the official ICD-10-CM" in out


def test_wrong_description_is_flagged_for_billed_and_history_codes(session):
    rec = _record()
    rec["codes"][0].update(code="Q63.2", description="Renal hypoplasia")
    rec["history_only"] = [{"code": "Z98.1", "description": "Bone graft", "quote": "History of gout.", "quote_found": True}]
    _, out = session(["s"], [rec])
    assert 'Q63.2 is officially "Ectopic kidney"' in out
    assert 'Z98.1 is officially "Arthrodesis status"' in out


def test_official_code_and_description_are_not_flagged(session):
    rec = _record()
    rec["codes"][0]["description"] = "Essential (primary) hypertension"
    _, out = session(["s"], [rec])
    assert "!!" not in out


def test_warning_clears_once_the_code_is_fixed_and_never_blocks_verify(session):
    rec = _record()
    rec["codes"][0].update(code="R51", description="Headache")
    fix = ["d", "1", "a", "R51.9", "Headache, unspecified", "n", "Increase lisinopril."]
    _, out = session([*fix, "s"], [rec])
    assert out.count("!!") == 1 and "R51.9  Headache, unspecified" in out
    rec = _record()
    rec["codes"][0].update(code="R51", description="Headache")
    assert session(["v"], [rec])[0][0]["verified"]


def test_shows_what_the_drafting_check_changed(session):
    rec = _record()
    rec["codes"][0].update(code="Q60.3", description="Renal hypoplasia, unilateral")
    rec["history_only"] = [{"code": "R51", "description": "Headache", "quote": "History of gout.", "quote_found": True}]
    rec["draft"]["validation"] = {"changes": [
        {"section": "codes", "from": "Q63.2", "drafted_description": "Renal hypoplasia", "action": "replaced", "to": "Q60.3", "reason": "one side"},
        {"section": "history_only", "from": "R51", "drafted_description": "Headache", "action": "unresolved", "to": None, "reason": "", "not_offered": "I10"},
    ]}
    _, out = session(["s"], [rec])
    assert '~~ replaced: first drafted as Q63.2 "Renal hypoplasia" (one side)' in out
    assert "~~ unresolved: the model found no fitting code, suggested I10" in out
