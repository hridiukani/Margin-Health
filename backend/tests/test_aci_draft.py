"""Reference coding drafts, using a fake LLM (no API calls)."""

import json

import pytest

from margin.data.aci import draft
from margin.data.jsonl import read_jsonl, write_jsonl
from margin.llm.provider import BaseProvider, LLMError, Usage

NOTE_TEXT = """CHIEF COMPLAINT

Follow-up.

HISTORY OF PRESENT ILLNESS

The patient has a history of hypertension and gout. Gout has been quiet for years.

ASSESSMENT AND PLAN

Hypertension.
Medical Reasoning: Blood pressure is elevated today.
Medical Treatment: Increase lisinopril to 20 mg daily.
"""

GOOD = {
    "mdm": {"problems": "moderate", "data": "straightforward", "risk": "moderate", "rationale": "Uncontrolled HTN, Rx change."},
    "em_level": "99214",
    "codes": [
        {"code": "i10", "description": "Essential (primary) hypertension", "chronic": True, "quote": "Increase   lisinopril to 20 mg daily."},
        {"code": "I10", "description": "dup", "chronic": True, "quote": "Hypertension."},
    ],
    "history_only": [{"code": "M109", "description": "Gout, unspecified", "quote": "history of hypertension and gout"}],
}


class FakeLLM(BaseProvider):
    name = "fake"

    def __init__(self, responses):
        super().__init__("fake-1")
        self.responses = list(responses)
        self.calls = 0

    def _call(self, system, user, *, json_mode, max_tokens):
        self.calls += 1
        r = self.responses.pop(0)
        return (r if isinstance(r, str) else json.dumps(r)), Usage(input_tokens=900, output_tokens=300)


def _note(note_id="D2N001", text=NOTE_TEXT):
    return {"note_id": note_id, "note_text": text}


def test_draft_note_normalizes_and_checks_quotes():
    rec = draft.draft_note(FakeLLM([GOOD]), _note())
    assert rec["verified"] is False
    assert rec["em_level"] == "99214"
    assert [c["code"] for c in rec["codes"]] == ["I10"]  # normalized and de-duplicated
    assert rec["codes"][0]["quote_found"] is True  # whitespace/case-insensitive match
    assert rec["history_only"][0]["code"] == "M10.9"  # dot inserted
    assert rec["draft"]["codes"] == ["I10"] and rec["draft"]["model"] == "fake-1"
    assert rec["draft"]["usage"]["total_tokens"] == 1200
    assert "reasoning_effort" in rec["draft"] and "model" not in rec["draft"]["usage"]


def test_cli_passes_model_and_effort_to_draft_role(monkeypatch, tmp_path):
    seen = {}

    def fake_get_provider(**kwargs):
        seen.update(kwargs)
        return FakeLLM([GOOD])

    monkeypatch.setattr(draft, "get_provider", fake_get_provider)
    monkeypatch.setattr(draft, "read_jsonl", lambda _: [_note()])
    monkeypatch.setattr(draft, "draft_all", lambda llm, notes, **kw: {
        "drafted": 0, "failed": 0, "skipped": 0, "total_with_coding": 0, "remaining": 1})
    draft.main(["--model", "openai/gpt-oss-20b", "--reasoning-effort", "medium"])
    assert seen == {"role": "draft", "model": "openai/gpt-oss-20b", "reasoning_effort": "medium"}


def test_em_level_comes_from_mdm_elements_not_stated_level():
    raw = {**GOOD, "em_level": "99215"}
    rec = draft.draft_note(FakeLLM([raw]), _note())
    assert rec["em_level"] == "99214"
    assert rec["draft"]["stated_em_level"] == "99215"
    assert any("stated" in w for w in rec["draft"]["warnings"])


def test_fabricated_quote_is_flagged():
    raw = {**GOOD, "codes": [{"code": "I10", "description": "Essential (primary) hypertension", "chronic": True, "quote": "BP 190/110 in clinic"}]}
    rec = draft.draft_note(FakeLLM([raw]), _note())
    assert rec["codes"][0]["quote_found"] is False
    assert any("not found" in w for w in rec["draft"]["warnings"])


def test_malformed_codes_are_dropped_with_warning():
    raw = {**GOOD, "codes": [*GOOD["codes"], {"code": "hypertension", "quote": "x"}]}
    rec = draft.draft_note(FakeLLM([raw]), _note())
    assert [c["code"] for c in rec["codes"]] == ["I10"]
    assert any("malformed" in w for w in rec["draft"]["warnings"])


@pytest.mark.parametrize(
    "raw",
    [
        {**GOOD, "codes": []},
        {**GOOD, "mdm": {"problems": "huge", "data": "low", "risk": "low"}},
    ],
)
def test_unusable_drafts_raise(raw):
    with pytest.raises(LLMError):
        draft.draft_note(FakeLLM([raw]), _note())


def test_history_only_excludes_coded_conditions():
    raw = {**GOOD, "history_only": [{"code": "I10", "description": "Essential (primary) hypertension", "quote": "history of hypertension"}]}
    rec = draft.draft_note(FakeLLM([raw]), _note())
    assert rec["history_only"] == []


def test_draft_all_is_resumable_and_never_overwrites_verified(tmp_path):
    out = tmp_path / "reference_coding.jsonl"
    notes = [_note("D2N001"), _note("D2N002"), _note("D2N003")]

    llm = FakeLLM([GOOD, "not json at all", GOOD])
    stats = draft.draft_all(llm, notes, out, log=lambda *_: None)
    assert stats == {"drafted": 2, "skipped": 0, "failed": 1, "total_with_coding": 2, "remaining": 1}
    assert [r["note_id"] for r in read_jsonl(out)] == ["D2N001", "D2N003"]

    # Mark one verified; a redraft must skip it and only fill the gap / redo the unverified one.
    records = read_jsonl(out)
    records[0]["verified"] = True
    write_jsonl(out, records)
    llm = FakeLLM([GOOD, GOOD])
    stats = draft.draft_all(llm, notes, out, redraft=True, log=lambda *_: None)
    assert stats == {"drafted": 2, "skipped": 1, "failed": 0, "total_with_coding": 3, "remaining": 0}
    after = {r["note_id"]: r for r in read_jsonl(out)}
    assert after["D2N001"]["verified"] is True
    assert list(after) == ["D2N001", "D2N002", "D2N003"]


def test_draft_all_stops_cleanly_on_daily_limit(tmp_path):
    from margin.llm.provider import DailyLimitError

    class Quota(FakeLLM):
        def _call(self, system, user, *, json_mode, max_tokens):
            if self.calls == 2:
                raise DailyLimitError("groq daily limit reached", 433.0)
            return super()._call(system, user, json_mode=json_mode, max_tokens=max_tokens)

    out = tmp_path / "rc.jsonl"
    notes = [_note(f"D2N00{i}") for i in range(1, 6)]
    llm = Quota([GOOD] * 5)
    stats = draft.draft_all(llm, notes, out, log=lambda *_: None)
    assert stats["stopped"] == "daily_limit"
    assert stats["drafted"] == 2 and stats["failed"] == 0
    assert stats["total_with_coding"] == 2 and stats["remaining"] == 3
    assert llm.calls == 2  # stopped instead of hammering the API for the other notes
    assert [r["note_id"] for r in read_jsonl(out)] == ["D2N001", "D2N002"]

    # Tomorrow: the same command resumes where it stopped.
    stats = draft.draft_all(FakeLLM([GOOD] * 3), notes, out, log=lambda *_: None)
    assert stats["drafted"] == 3 and stats["skipped"] == 2 and stats["remaining"] == 0


def test_draft_all_respects_limit_and_ids(tmp_path):
    out = tmp_path / "rc.jsonl"
    notes = [_note(f"D2N00{i}") for i in range(1, 5)]
    llm = FakeLLM([GOOD] * 4)
    draft.draft_all(llm, notes, out, limit=2, log=lambda *_: None)
    assert llm.calls == 2
    draft.draft_all(llm, notes, out, ids={"D2N004"}, log=lambda *_: None)
    assert [r["note_id"] for r in read_jsonl(out)] == ["D2N001", "D2N002", "D2N004"]


def test_cli_eval_subset_limits_notes(monkeypatch):
    seen = {}
    monkeypatch.setattr(draft, "get_provider", lambda **kw: FakeLLM([]))
    monkeypatch.setattr(draft, "read_jsonl", lambda _: [_note("D2N001"), _note("D2N002"), _note("D2N003")])
    monkeypatch.setattr(draft, "load_eval_subset", lambda: ["D2N002", "D2N003"])

    def fake_draft_all(llm, notes, **kw):
        seen["notes"] = [n["note_id"] for n in notes]
        seen["ids"] = kw["ids"]
        return {"drafted": 0, "failed": 0, "skipped": 0, "total_with_coding": 0, "remaining": 2}

    monkeypatch.setattr(draft, "draft_all", fake_draft_all)
    draft.main(["--eval-subset", "--ids", "D2N001", "D2N003"])
    assert seen == {"notes": ["D2N002", "D2N003"], "ids": {"D2N003"}}


def test_prompt_contains_note_verbatim():
    assert NOTE_TEXT in draft.build_user_prompt(NOTE_TEXT)


# --- checking codes against the official list ------------------------------

UNOFFICIAL = {**GOOD, "codes": [{"code": "M54.5", "description": "Low back pain", "chronic": False, "quote": "Hypertension."}]}
FIX = {"items": [{"item": 1, "code": "M54.50", "reason": "unspecified"}]}


def test_drafting_checks_codes_with_one_extra_request():
    llm = FakeLLM([UNOFFICIAL, FIX])
    rec = draft.draft_note(llm, _note())
    assert llm.calls == 2
    assert rec["codes"][0]["code"] == "M54.50" and rec["verified"] is False


def test_draft_survives_a_failed_check_and_is_checked_later(tmp_path):
    class CheckFails(FakeLLM):
        def _call(self, *args, **kwargs):
            if self.calls == 1:
                raise LLMError("boom")
            return super()._call(*args, **kwargs)

    out = tmp_path / "rc.jsonl"
    draft.draft_all(CheckFails([UNOFFICIAL]), [_note()], out, log=lambda *_: None)
    assert read_jsonl(out)[0]["codes"][0]["code"] == "M54.5"

    stats = draft.validate_all(FakeLLM([FIX]), [_note()], out, log=lambda *_: None)
    assert (stats["checked"], stats["tokens"]) == (1, 1200)
    assert read_jsonl(out)[0]["codes"][0]["code"] == "M54.50"


def test_validate_all_asks_once_and_skips_clean_and_verified(tmp_path):
    out = tmp_path / "rc.jsonl"
    item = {"code": "M54.5", "description": "Low back pain", "chronic": False, "quote": "Hypertension.", "quote_found": True}

    def rec(note_id, verified=False, **changes):
        return {"note_id": note_id, "verified": verified, "em_level": "99213", "mdm": {}, "codes": [{**item, **changes}],
                "history_only": [], "draft": {"warnings": []}, "review": None}

    records = [rec("D2N001"), rec("D2N002", verified=True), rec("D2N003", code="I10", description="Essential (primary) hypertension")]
    write_jsonl(out, records)
    notes = [_note(r["note_id"]) for r in records]
    none_fits = {"items": [{"item": 1, "code": None, "reason": "none fits"}]}
    llm = FakeLLM([none_fits])
    assert draft.validate_all(llm, notes, out, log=lambda *_: None)["checked"] == 1
    assert draft.validate_all(llm, notes, out, log=lambda *_: None)["to_check"] == 0  # still flagged, but already asked
    assert llm.calls == 1
    assert read_jsonl(out)[1:] == records[1:]


def test_recheck_all_stops_before_the_token_budget(tmp_path):
    out = tmp_path / "rc.jsonl"
    notes = [_note("D2N001"), _note("D2N002")]
    none_fits = {"items": [{"item": 1, "code": None}]}
    draft.draft_all(FakeLLM([UNOFFICIAL, none_fits] * 2), notes, out, log=lambda *_: None)
    targets = {"D2N001": ["M54.5"], "D2N002": ["M54.5"]}
    llm = FakeLLM([FIX, FIX])
    stats = draft.recheck_all(llm, notes, targets, out, token_budget=draft.RECHECK_TOKEN_RESERVE, log=lambda *_: None)
    assert (stats["checked"], stats["stopped"], llm.calls) == (1, "token_budget", 1)
    assert [r["codes"][0]["code"] for r in read_jsonl(out)] == ["M54.50", "M54.5"]


def test_tokens_last_24h_counts_only_this_model_and_window(tmp_path):
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    log = tmp_path / "calls.jsonl"
    write_jsonl(log, [
        {"time": now.isoformat(), "model": "a", "total_tokens": 5},
        {"time": now.isoformat(), "model": "b", "total_tokens": 7},
        {"time": (now - timedelta(hours=25)).isoformat(), "model": "a", "total_tokens": 11},
    ])
    assert draft.tokens_last_24h(log, "a") == 5
