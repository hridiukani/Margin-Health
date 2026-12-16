"""Demo data layer: charts, saved reviews, answer key, eval summary (temp runs, no model calls)."""

import json

import pytest

from margin.data.datasets import load_dataset
from margin.demo import data as d
from margin.evals import runner

DEV = load_dataset("stress", subset="dev")
NOTE, LABEL = next((n, l) for n, l in DEV if l["issues"] and l["issues"][0].get("code"))  # a chart with a code issue
CLEAN_NOTE, CLEAN_LABEL = next((n, l) for n, l in DEV if not l["issues"])


def finding(type_, code, evidence="", grounding="grounded", severity="high"):
    return {"type": type_, "code": code, "severity": severity, "explanation": "why", "evidence": evidence,
            "grounding": grounding, "source": "model"}


def review(note, findings=(), level=None, verdict=None):
    findings = list(findings)
    return {
        "note_id": note["note_id"], "dataset": "stress", "verdict": verdict or ("flag" if findings else "pass"),
        "model_verdict": "pass", "recommended_em_level": level or note["submitted_claim"]["em_level"],
        "recommended_icd10": note["submitted_claim"]["icd10_codes"],
        "mdm": {"problems": "low", "data": "straightforward", "risk": "moderate"}, "findings": findings,
        "confidence": 0.8, "ungrounded_findings": 0, "submitted_claim": note["submitted_claim"], "provider": "groq",
        "model": "qwen/qwen3.8-27b", "prompt_version": "agent-v3a",
        "usage": {"input_tokens": 1000, "output_tokens": 200, "latency_s": 1.5},
    }


@pytest.fixture
def runs(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(d, "RUNS_DIR", tmp_path / "runs")
    d.clear_caches()

    def make(prompt_version, reviews):
        store = runner.RunStore(runner.RunConfig("stress", None, "groq", "qwen/qwen3.8-27b", prompt_version))
        store.start()
        for note, rev in reviews:
            store.append({"note_id": note["note_id"], "status": "ok", "note_digest": runner.note_digest(note),
                          "review": rev})
        return store.path.stem

    return make


def test_chart_list_is_the_dev_split_with_an_issue_flag_only():
    charts = d.list_charts()
    assert len(charts) == 30 and sum(c["has_issue"] for c in charts) == 18
    assert set(charts[0]) == {"note_id", "chief_complaint", "age", "sex", "has_issue"}
    assert all(c["chief_complaint"] for c in charts)


def test_chart_has_note_and_billed_claim_with_descriptions_but_no_label():
    chart = d.get_chart(NOTE["note_id"])
    assert chart["note_text"] == NOTE["note_text"]
    assert [c["code"] for c in chart["claim"]["icd10"]] == NOTE["submitted_claim"]["icd10_codes"]
    assert all(c["description"] for c in chart["claim"]["icd10"])
    text = json.dumps(chart)
    assert "correct_em_level" not in text and "issues" not in text
    with pytest.raises(KeyError):
        d.get_chart("syn-9999")


def test_prepared_review_locates_quotes_and_marks_ungrounded_ones():
    sentence = NOTE["note_text"].splitlines()[5].strip()
    rev = review(NOTE, [finding("uncoded_chronic_condition", "I10", sentence.upper()),
                        finding("missing_required_element", "K21.9", "words the note never says", "ungrounded")])
    out = d.prepare_review(rev, NOTE, source="saved")
    good, bad = out["findings"]
    start, end = good["span"]
    assert NOTE["note_text"][start:end].lower() == sentence.lower()
    assert bad["span"] is None and bad["counted"] is False
    assert out["verdict_text"] == "Flag for review, 1 finding"  # ungrounded findings don't count
    assert out["mdm"][2] == {"element": "risk", "rating": "moderate", "meaning": d.MDM_MEANING["risk"]["moderate"]}
    assert out["footer"]["cost_usd"] == pytest.approx((1000 * 0.80 + 200 * 4.00) / 1e6)
    assert d.prepare_review(review(NOTE), NOTE, source="saved")["verdict_text"] == "Looks correct"


def test_saved_review_and_its_gaps(runs):
    key = runs("agent-v3a", [(NOTE, review(NOTE))])
    assert d.saved_review(NOTE["note_id"], key)["available"] is True
    assert "no saved review" in d.saved_review(CLEAN_NOTE["note_id"], key)["reason"]
    changed = {**NOTE, "submitted_claim": {**NOTE["submitted_claim"], "em_level": "99215"}}
    store = runner.RunStore.open_existing(key)
    store.append({"note_id": NOTE["note_id"], "status": "ok", "note_digest": runner.note_digest(changed),
                  "review": review(changed)})
    assert "label correction" in d.saved_review(NOTE["note_id"], key)["reason"]
    assert d.saved_review(NOTE["note_id"], None)["available"] is False


def test_demo_run_is_the_setting_or_the_most_complete_run(runs):
    older = runs("agent-v2", [(NOTE, review(NOTE))])
    newer = runs("agent-v3a", [(NOTE, review(NOTE)), (CLEAN_NOTE, review(CLEAN_NOTE))])
    assert d.resolve_demo_run({}) == newer
    assert d.resolve_demo_run({"DEMO_RUN": older}) == older


def test_answer_key_scores_the_agent():
    issue = LABEL["issues"][0]
    right = review(NOTE, [finding(issue["type"], issue.get("code"), "")], level=LABEL["correct_em_level"])
    key = d.answer_key(NOTE["note_id"], right)
    assert key["gold_em_level"] == LABEL["correct_em_level"] and key["issues"][0]["type"] == issue["type"]
    assert key["scoring"] == {"level_correct": True, "verdict_correct": True, "findings": ["correct"], "missed": []}
    wrong = d.answer_key(CLEAN_NOTE["note_id"], review(CLEAN_NOTE, [finding("unsupported_diagnosis", "E55.9")]))
    assert wrong["clean"] and wrong["scoring"]["findings"] == ["false_positive"]
    assert wrong["scoring"]["verdict_correct"] is False
    assert "scoring" not in d.answer_key(NOTE["note_id"])


def _report(tmp_path, run_key, split, prompt, f1, scored=30, pending=0, stale=0, when="2026-12-14T10:00:00"):
    rep = {"generated_at": when,
           "run": {"run_key": run_key, "split": split, "dataset": "stress", "model": "qwen/qwen3.8-27b",
                   "prompt_version": prompt, "prompt_fingerprint": "abcd1234"},
           "charts": {"scored": scored, "selected": 30, "failed": 0, "pending": pending, "stale": stale},
           "metrics": {"chart_flags": {"precision": 0.5, "recall": 0.5, "f1": f1, "fp": 1, "clean_charts": 12},
                       "em_level": {"accuracy": 0.5, "correct": 15, "total": 30},
                       "icd10": {"precision": 0.7, "recall": 0.8}, "grounding": {"rate": 0.9},
                       "by_issue_type": {"em_level_too_high": {"tp": 2, "fp": 1, "fn": 1, "recall": 2 / 3, "gold": 3}},
                       "usage": {"tokens_per_chart": 1200, "latency_p50_s": 1.0, "cost_per_chart_usd": 0.0015}}}
    (tmp_path / f"{run_key}_{split}_{when[-8:].replace(':', '')}.json").write_text(json.dumps(rep), encoding="utf-8")


def test_eval_summary_picks_baseline_best_and_test(runs, tmp_path):
    v2 = runs("agent-v2", [])
    v3a = runs("agent-v3a", [])
    reports = tmp_path / "reports"
    reports.mkdir()
    _report(reports, v2, "dev", "agent-v2", 0.70)
    _report(reports, v3a, "dev", "agent-v3a", 0.50, when="2026-12-14T09:00:00")  # older report of the same run
    _report(reports, v3a, "dev", "agent-v3a", 0.78, scored=27, pending=3, stale=3)
    _report(reports, "deleted-run", "dev", "agent-v9", 0.99)  # its run no longer exists
    s = d.eval_summary(reports)
    assert [c["title"] for c in s["columns"]] == ["Baseline (dev)", "Current best (dev)"]
    assert s["columns"][1]["metrics"]["flag_f1"] == 0.78 and s["test_pending"] is True

    _report(reports, v3a, "test", "agent-v3a", 0.75)
    s = d.eval_summary(reports)
    assert s["columns"][-1]["title"] == "Current best (held-out test)" and s["test_pending"] is False


def test_incomplete_runs_are_not_the_current_best(runs, tmp_path):
    v2, v3b = runs("agent-v2", []), runs("agent-v3b", [])
    reports = tmp_path / "reports"
    reports.mkdir()
    _report(reports, v2, "dev", "agent-v2", 0.70)
    _report(reports, v3b, "dev", "agent-v3b", 0.90, scored=8, pending=22, stale=1)
    s = d.eval_summary(reports)
    assert [c["title"] for c in s["columns"]] == ["Baseline (dev)"]
    # The version history still lists it, marked incomplete, with what the version changed.
    assert [(h["prompt_version"], h["complete"]) for h in s["history"]] == [("agent-v2", True), ("agent-v3b", False)]
    assert s["history"][1]["change"]["title"] == d.PROMPT_CHANGES["agent-v3b"][0]
    assert s["history"][0]["by_issue_type"]["em_level_too_high"] == {
        "label": "E/M level billed too high", "recall": 2 / 3, "gold": 3, "tp": 2}


def test_every_prompt_version_says_what_it_changed():
    from margin.agent.prompt import PROMPTS

    assert set(d.PROMPT_CHANGES) == set(PROMPTS)
