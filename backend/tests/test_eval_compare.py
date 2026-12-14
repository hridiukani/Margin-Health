"""Comparing two eval runs chart by chart."""

import json

import pytest

from margin.evals import compare as cmp
from margin.evals import runner
from tests.test_eval_metrics import CLAIM, MISSING, finding, label, review

CLEAN = label(level="99213")
ERROR = label([MISSING], level="99213")
PAIRS = [({"note_id": i, "submitted_claim": CLAIM}, lab) for i, lab in (("a", CLEAN), ("b", ERROR), ("c", CLEAN), ("d", CLEAN))]
DERIVED_HIGH = finding("em_level_too_high", "99213", "not_applicable", "derived")


def recs(**reviews):
    return {i: {"note_id": i, "status": "ok", "review": r} for i, r in reviews.items()}


BASE = recs(
    a=review("a", "flag", [DERIVED_HIGH], level="99212"),  # under-leveled clean chart
    b=review("b", "flag", [finding("missing_required_element", "K21.9")]),  # caught
    c=review("c", "pass"),
    d=review("d", "pass"),
)
NEW = recs(
    a=review("a", "pass"),  # fixed: level right, no longer flagged
    b=review("b", "pass", level="99212"),  # worse: missed and level off
    c=review("c", "pass"),
    # d failed in the new run, so it is skipped
)


def test_summary_and_deltas():
    r = cmp.compare(BASE, NEW, PAIRS)
    assert (r["compared"], r["skipped"]) == (3, 1)
    assert (r["base"]["too_low"], r["new"]["too_low"]) == (1, 1)
    assert (r["base"]["clean_flagged"], r["new"]["clean_flagged"]) == (1, 0)
    assert (r["base"]["flag_recall"], r["new"]["flag_recall"]) == (1.0, 0.0)


def test_worse_and_better_charts_are_listed_with_reasons():
    r = cmp.compare(BASE, NEW, PAIRS)
    assert set(r["worse"]) == {"b"}
    assert "level: 99213 -> 99212 (gold 99213)" in r["worse"]["b"]
    assert "flag: error chart now passed" in r["worse"]["b"]
    assert "new miss: missing_required_element K21.9" in r["worse"]["b"]
    assert set(r["better"]) == {"a"}
    assert "flag: clean chart now passes" in r["better"]["a"]
    assert "fixed false positive: em_level_too_high 99213" in r["better"]["a"]


def test_render_shows_metrics_and_worse_charts():
    text = cmp.render(cmp.compare(BASE, NEW, PAIRS), "v2", "v3")
    assert "Leveled too low" in text and "Clean charts flagged (of 2)" in text
    assert "-100.0 pts" in text  # recall 100% -> 0%
    assert "Charts that got worse (1):" in text and "- b: level" in text


def test_resolve_run_by_version_or_run_key(tmp_path):
    key = runner.RunConfig("stress", None, "", "qwen/qwen3.8-27b", "agent-v2").run_key
    (tmp_path / f"{key}.jsonl").write_text("", encoding="utf-8")
    (tmp_path / "old-run.jsonl").write_text("", encoding="utf-8")
    assert cmp.resolve_run("agent-v2", "stress", "qwen/qwen3.8-27b", tmp_path).stem == key
    assert cmp.resolve_run("old-run", "stress", "qwen/qwen3.8-27b", tmp_path).stem == "old-run"
    with pytest.raises(FileNotFoundError):
        cmp.resolve_run("agent-v2", "stress", "other-model", tmp_path)


def test_cli_compares_saved_runs(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path)
    from margin.data.datasets import load_dataset

    pairs = load_dataset("stress", subset="dev")[:2]
    for name in ("base", "new"):
        rows = [{"note_id": n["note_id"], "status": "ok", "review": {**review(n["note_id"], "pass"),
                 "recommended_em_level": l["correct_em_level"], "submitted_claim": n["submitted_claim"]}}
                for n, l in pairs]
        (tmp_path / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    cmp.main(["--split", "dev", "--base", "base", "--new", "new", "--out-dir", str(tmp_path / "out")])
    out = capsys.readouterr().out
    assert "base  vs  new" in out and "(2 charts compared, 28 skipped)" in out and "Charts that got worse (0)" in out
    assert len(list((tmp_path / "out").glob("*_compare_dev_base_vs_new.md"))) == 1


def test_reviews_of_a_changed_claim_are_not_compared():
    changed = [({**n, "submitted_claim": {"em_level": "99214", "icd10_codes": ["I10"]}} if n["note_id"] == "a" else n, l)
               for n, l in PAIRS]
    r = cmp.compare(BASE, NEW, changed)
    assert (r["compared"], r["skipped"]) == (2, 2)  # a is stale, d failed
    assert "a" not in r["better"]
