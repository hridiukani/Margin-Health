"""The validation pass over drafted codes, using a fake LLM (no API calls)."""

import json

import pytest

from margin.data.aci.validate import SYSTEM_PROMPT, build_user_prompt, flagged, offered_codes, recheck_record, validate_record
from margin.llm.provider import BaseProvider, Usage

NOTE = "ASSESSMENT\nLow back pain. Small left kidney since birth. Hypertension.\n"


class FakeLLM(BaseProvider):
    name = "fake"

    def __init__(self, *answers):
        super().__init__("fake-1")
        self.answers = list(answers)
        self.prompts = []

    def _call(self, system, user, *, json_mode, max_tokens):
        self.prompts.append(user)
        a = self.answers.pop(0)
        return (a if isinstance(a, str) else json.dumps({"items": a})), Usage(input_tokens=500, output_tokens=50)


def _item(code, description):
    return {"code": code, "description": description, "quote": "Low back pain.", "quote_found": True}


def _record(codes, history=()):
    return {
        "note_id": "D2N001", "verified": False, "em_level": "99213", "mdm": {},
        "codes": [{**c, "chronic": False} for c in codes], "history_only": list(history),
        "draft": {"codes": [c["code"] for c in codes], "history_only": [h["code"] for h in history],
                  "warnings": [f"quote for {codes[0]['code']} not found verbatim in note"]},
        "review": None,
    }


def test_clean_draft_makes_no_request():
    llm = FakeLLM()
    out = validate_record(llm, _record([_item("I10", "essential (primary) hypertension")]), NOTE)
    assert llm.prompts == []
    assert out["codes"][0]["description"] == "Essential (primary) hypertension"
    assert out["draft"]["validation"]["usage"] is None


def test_unofficial_code_is_replaced_and_gets_the_official_description():
    rec = _record([_item("M54.5", "Low back pain")])
    out = validate_record(FakeLLM([{"item": 1, "code": "M54.50", "reason": "unspecified"}]), rec, NOTE)
    assert (out["codes"][0]["code"], out["codes"][0]["description"]) == ("M54.50", "Low back pain, unspecified")
    assert out["draft"]["codes"] == ["M54.50"]
    assert out["draft"]["warnings"] == ["quote for M54.50 not found verbatim in note"]
    change = out["draft"]["validation"]["changes"][0]
    assert (change["action"], change["from"], change["drafted_description"]) == ("replaced", "M54.5", "Low back pain")
    assert flagged(out) == [] and out["verified"] is False
    assert rec["codes"][0]["code"] == "M54.5"  # the input isn't modified


def test_confirmed_code_takes_the_official_description():
    out = validate_record(FakeLLM([{"item": 1, "code": "K59.00"}]), _record([_item("K59.00", "Functional constipation")]), NOTE)
    assert out["codes"][0]["description"] == "Constipation, unspecified"
    assert out["draft"]["validation"]["changes"][0]["action"] == "confirmed"


def test_one_request_covers_billed_and_history_codes():
    llm = FakeLLM([{"item": 1, "code": "M54.50"}, {"item": 2, "code": "Q60.3"}])
    out = validate_record(llm, _record([_item("M54.5", "Low back pain")], [_item("Q63.2", "Renal hypoplasia")]), NOTE)
    assert len(llm.prompts) == 1
    assert "Official description of Q63.2: Ectopic kidney" in llm.prompts[0]
    assert "M54.50: Low back pain, unspecified" in llm.prompts[0] and NOTE in llm.prompts[0]
    assert out["history_only"][0]["description"] == "Renal hypoplasia, unilateral"


@pytest.mark.parametrize("answer", [
    [{"item": 1, "code": None, "reason": "none fits"}],
    [{"item": 1, "code": "M54.5"}],  # can't confirm a code that isn't official
    [{"item": 1, "code": "I10"}],  # official, but never shown with its description
    [],
    "not json",
])
def test_unsettled_code_stays_as_drafted_and_still_warns(answer):
    llm = FakeLLM(answer)
    out = validate_record(llm, _record([_item("M54.5", "Low back pain")]), NOTE)
    assert (out["codes"][0]["code"], out["codes"][0]["description"]) == ("M54.5", "Low back pain")
    assert len(flagged(out)) == 1
    assert out["draft"]["validation"]["changes"][0]["action"] == "unresolved"
    assert out["draft"]["validation"]["usage"]["total_tokens"] == 550  # tokens counted even if unreadable
    assert len(llm.prompts) == 1  # asked once, never again


def test_codes_that_settle_on_the_same_one_are_merged():
    rec = _record([_item("M54.5", "Low back pain"), _item("M54.50", "Low back pain, unspecified")])
    out = validate_record(FakeLLM([{"item": 1, "code": "M54.50"}]), rec, NOTE)
    assert [c["code"] for c in out["codes"]] == ["M54.50"]
    assert out["draft"]["validation"]["dropped_duplicates"] == ["M54.50"]


def test_verified_coding_is_refused():
    with pytest.raises(ValueError):
        validate_record(FakeLLM(), {**_record([_item("M54.5", "x")]), "verified": True}, NOTE)


def test_prompt_marks_unofficial_codes():
    prompt = build_user_prompt(NOTE, flagged(_record([_item("M54.5", "Low back pain")])))
    assert "none, this is not a billable code" in prompt


def test_prompt_allows_untreated_history_and_forbids_inferred_detail():
    assert "Code it even if it was not assessed or treated at this visit" in SYSTEM_PROMPT
    assert "choose the unspecified code and say in the reason" in SYSTEM_PROMPT
    assert "most specific code" not in SYSTEM_PROMPT


def test_unspecified_code_named_by_the_quote_is_offered():
    item = {"code": "F33.9", "description": "Major depressive disorder, unspecified", "quote": "Depression. Doing well."}
    assert "F32.A" in offered_codes(item)


def _checked():
    rec = _record([_item("G43.909", "Migraine, not acute")], [_item("M19.9", "Arthritis, unspecified")])
    return validate_record(FakeLLM([{"item": 1, "code": "G43.009"}, {"item": 2, "code": None, "reason": "not treated"}]), rec, NOTE)


def test_recheck_asks_from_the_first_draft_and_keeps_the_earlier_answer():
    before = _checked()
    llm = FakeLLM([{"item": 1, "code": "G43.909", "reason": "aura not stated"}])
    after = recheck_record(llm, before, NOTE, ["G43.909"])
    assert "Drafted code: G43.909" in llm.prompts[0] and "Drafted code: M19.9" not in llm.prompts[0]
    assert after["codes"][0]["description"] == "Migraine, unspecified, not intractable, without status migrainosus"
    assert after["draft"]["codes"] == ["G43.909"]
    assert after["draft"]["warnings"] == ["quote for G43.909 not found verbatim in note"]
    validation = after["draft"]["validation"]
    assert [c["action"] for c in validation["changes"]] == ["confirmed", "unresolved"]
    assert validation["rechecks"][0]["earlier"][0]["to"] == "G43.009"
    assert after["verified"] is False and after["history_only"] == before["history_only"]


def test_recheck_settles_a_history_code():
    after = recheck_record(FakeLLM([{"item": 1, "code": "M19.90"}]), _checked(), NOTE, ["M19.9"])
    assert after["history_only"][0]["code"] == "M19.90" and flagged(after) == []


def test_recheck_with_no_fitting_code_brings_back_the_first_draft():
    after = recheck_record(FakeLLM([{"item": 1, "code": None}]), _checked(), NOTE, ["G43.909"])
    assert after["codes"][0]["description"] == "Migraine, not acute"
    assert [c["code"] for _, c in flagged(after)] == ["G43.909", "M19.9"]


def test_recheck_refuses_unknown_codes_and_verified_codings():
    with pytest.raises(ValueError):
        recheck_record(FakeLLM(), _checked(), NOTE, ["I10"])
    with pytest.raises(ValueError):
        recheck_record(FakeLLM(), {**_checked(), "verified": True}, NOTE, ["G43.909"])
