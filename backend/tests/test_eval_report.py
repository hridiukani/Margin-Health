"""Eval report building and rendering, on hand-built results."""

import json

from tests.test_eval_metrics import CLAIM, MISSING, finding, label, review

from margin.evals import report as rep

META = {"run_key": "stress-all-qwen-qwen3.8-27b-agent-v2", "run_uid": "abc123", "dataset": "stress", "subset": None,
        "provider": "groq", "model": "qwen/qwen3.8-27b", "prompt_version": "agent-v2"}


def rev(note_id, *args, **kw):
    return {**review(note_id, *args, **kw), "prompt_version": "agent-v2"}


PAIRS = [({"note_id": f"c{i}", "submitted_claim": CLAIM}, lab) for i, lab in enumerate([label([MISSING]), label(), label(), label([MISSING])], 1)]
RECORDS = {
    "c1": {"note_id": "c1", "status": "ok", "review": rev("c1", "flag", [finding("missing_required_element", "K21.9")])},
    "c2": {"note_id": "c2", "status": "ok", "review": rev("c2", "flag", [finding("unsupported_diagnosis", "E55.9", evidence="a | b")])},
    "c3": {"note_id": "c3", "status": "failed", "error": "bad JSON"},
    # c4 pending (daily limit)
}
USAGE = {"c1": {"model": "qwen/qwen3.8-27b", "input_tokens": 1000, "output_tokens": 250, "latency_s": 2.0, "calls": 1},
         "c2": {"model": "qwen/qwen3.8-27b", "input_tokens": 900, "output_tokens": 200, "latency_s": 4.0, "calls": 1}}


def build():
    return rep.build_report(META, PAIRS, RECORDS, {"in_dataset": 60, "selected": 4}, USAGE, limit=4,
                            describe={"E55.9": "Vitamin D deficiency, unspecified"}.get)


def test_report_counts_and_partial_status():
    r = build()
    assert r["run"]["model"] == "qwen/qwen3.8-27b" and r["run"]["prompt_version"] == "agent-v2" and r["run"]["limit"] == 4
    c = r["charts"]
    assert (c["scored"], c["failed"], c["pending"], c["complete"]) == (2, 1, 1, False)
    assert r["pending_charts"] == ["c4"] and r["failed_charts"] == [{"note_id": "c3", "error": "bad JSON"}]


def test_report_metrics_cover_scored_charts_only():
    m = build()["metrics"]
    assert (m["chart_flags"]["tp"], m["chart_flags"]["fp"], m["chart_flags"]["false_flag_rate"]) == (1, 1, 1.0)
    assert m["usage"]["tokens_per_chart"] == 1175
    # (1000*0.80 + 250*4.00) / 1e6 = 0.0018 and (900*0.80 + 200*4.00) / 1e6 = 0.00152
    assert abs(m["usage"]["cost_per_chart_usd"] - 0.00166) < 1e-9


def test_terminal_table_and_markdown():
    r = build()
    table = rep.render_table(r)
    assert "Chart flag precision" in table and "50.0%" in table and "PARTIAL RUN" in table
    assert "$0.00166" in table and "$1.66 per 1,000" in table
    md = rep.render_markdown(r)
    assert "## Error analysis" in md and "### False positives (1)" in md
    assert "| c2 | unsupported_diagnosis | E55.9 (Vitamin D deficiency, unspecified) | yes |" in md
    assert "a \\| b" in md  # pipes in quotes don't break the table
    assert "- c3: bad JSON" in md


def test_aci_header_shows_verified_count():
    r = rep.build_report({**META, "dataset": "aci", "subset": "eval"}, [], {}, {"in_dataset": 50, "verified": 12, "selected": 12}, {})
    assert "ACI verified charts: 12 of 50" in rep.render_table(r)


def test_save_report_writes_timestamped_json_and_markdown(tmp_path):
    json_path, md_path = rep.save_report(build(), tmp_path)
    assert json_path.name.endswith("_stress-all-qwen-qwen3.8-27b-agent-v2.json")
    assert md_path.name.endswith("_stress-all-qwen-qwen3.8-27b-agent-v2.md")
    assert json.loads(json_path.read_text(encoding="utf-8"))["run"]["run_uid"] == "abc123"


def test_reviews_of_a_changed_claim_count_as_stale_and_pending():
    pairs = [({**n, "submitted_claim": {"em_level": "99214", "icd10_codes": []}} if n["note_id"] == "c1" else n, l)
             for n, l in PAIRS]
    r = rep.build_report(META, pairs, RECORDS, {"in_dataset": 60, "selected": 4}, USAGE)
    assert r["stale_charts"] == ["c1"] and r["charts"]["scored"] == 1 and r["charts"]["pending"] == 2
    assert "incl. 1 stale" in rep.render_table(r)
