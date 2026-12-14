import pytest

from margin.evals import metrics as m


def finding(type_, code=None, grounding="grounded", source="model", explanation="x", evidence="q"):
    return {"type": type_, "code": code, "severity": "high", "explanation": explanation, "evidence": evidence,
            "grounding": grounding, "source": source}


CLAIM = {"em_level": "99213", "icd10_codes": ["I10"]}  # the claim every hand-built note was "reviewed" with


def review(note_id, verdict, findings=(), level="99213", icd10=("I10",), mdm=None):
    return {"note_id": note_id, "submitted_claim": CLAIM, "verdict": verdict, "findings": list(findings), "recommended_em_level": level,
            "recommended_icd10": list(icd10), "mdm": mdm or {"problems": "low", "data": "low", "risk": "low"}}


def label(issues=(), level="99213", icd10=("I10",)):
    return {"issues": list(issues), "correct_em_level": level, "supported_icd10": list(icd10),
            "mdm": {"problems": "low", "data": "low", "risk": "low"}}


MISSING = {"type": "missing_required_element", "code": "K21.9"}
TOO_HIGH = {"type": "em_level_too_high", "billed": "99214", "expected": "99213"}

PAIRS = [
    # 1. true positive, correct type and code
    (review("c1", "flag", [finding("missing_required_element", "K21.9")]), label([MISSING])),
    # 2. clean chart wrongly flagged
    (review("c2", "flag", [finding("uncoded_chronic_condition", "K58.9")], icd10=("I10", "K58.9")), label()),
    # 3. level issue caught by a derived finding (no code match needed)
    (review("c3", "flag", [finding("em_level_too_high", "99214", "not_applicable", "derived")]), label([TOO_HIGH])),
    # 4. missed error: only an ungrounded finding, so the chart passes
    (review("c4", "pass", [finding("missing_required_element", "K21.9", "ungrounded")], level="99214"), label([MISSING])),
    # 5. clean and passed
    (review("c5", "pass"), label()),
    # 6. type confusion: right code, wrong type
    (review("c6", "flag", [finding("unsupported_diagnosis", "K21.9", "not_applicable")]), label([MISSING])),
]


def test_prf_handles_empty_denominators():
    assert m.prf(0, 0, 0) == {"tp": 0, "fp": 0, "fn": 0, "precision": None, "recall": None, "f1": None}
    assert m.prf(1, 1, 0)["f1"] == pytest.approx(2 / 3)


def test_percentile_matches_linear_interpolation():
    assert m.percentile([1, 2, 3, 4], 50) == 2.5
    assert m.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 95) == pytest.approx(9.55)
    assert m.percentile([], 50) is None


def test_chart_flags():
    r = m.chart_flags(PAIRS)
    # flagged: c1 c2 c3 c6; with issues: c1 c3 c4 c6
    assert (r["tp"], r["fp"], r["fn"], r["tn"]) == (3, 1, 1, 1)
    assert r["precision"] == 0.75 and r["recall"] == 0.75
    assert r["false_flag_rate"] == 0.5  # 1 of 2 clean charts flagged


def test_per_type_matching_uses_code_and_ignores_ungrounded():
    t = m.by_issue_type(PAIRS)
    mre = t["missing_required_element"]
    assert (mre["tp"], mre["fp"], mre["fn"], mre["gold"]) == (1, 0, 2, 3)  # c4 ungrounded and c6 wrong type miss
    assert t["em_level_too_high"]["recall"] == 1.0
    assert t["uncoded_chronic_condition"]["precision"] == 0.0
    assert t["unsupported_diagnosis"]["fp"] == 1


def test_em_level_accuracy():
    r = m.em_level(PAIRS)
    assert r["correct"] == 5 and r["total"] == 6 and r["recommended_too_high"] == 1 and r["off_by_one"] == 1


def test_icd10_precision_recall_and_category_level():
    pairs = [(review("a", "pass", icd10=("E11.65", "I10")), label(icd10=("E11.9", "I10")))]
    r = m.icd10_codes(pairs)
    assert r["precision"] == 0.5 and r["recall"] == 0.5
    assert r["category_precision"] == 1.0 and r["category_recall"] == 1.0  # E11 matches E11


def test_grounding_rate_counts_only_quoted_model_findings():
    r = m.grounding(PAIRS)
    assert (r["grounded"], r["ungrounded"], r["not_applicable"]) == (2, 1, 1)  # derived c3 finding excluded
    assert r["rate"] == pytest.approx(2 / 3)


def test_usage_tokens_latency_and_cost():
    per_chart = {
        "c1": {"model": "m", "input_tokens": 1000, "output_tokens": 200, "latency_s": 1.0, "calls": 1},
        "c2": {"model": "m", "input_tokens": 1000, "output_tokens": 300, "latency_s": 3.0, "calls": 2},
    }
    r = m.usage(per_chart, ["c1", "c2", "missing"], lambda model, i, o: (i + o) / 1_000_000)
    assert r["charts_with_usage"] == 2 and r["calls"] == 3
    assert r["tokens_per_chart"] == 1250 and r["latency_p50_s"] == 2.0
    assert r["cost_per_chart_usd"] == pytest.approx(0.00125)
    unpriced = m.usage(per_chart, ["c1"], lambda *a: None)
    assert unpriced["cost_per_chart_usd"] is None


def test_error_analysis_lists_every_mistake_by_chart():
    ea = m.error_analysis(PAIRS, describe={"K58.9": "Irritable bowel syndrome without diarrhea"}.get)
    fps = {(f["note_id"], f["type"]) for f in ea["false_positives"]}
    assert fps == {("c2", "uncoded_chronic_condition"), ("c6", "unsupported_diagnosis")}
    c2 = next(f for f in ea["false_positives"] if f["note_id"] == "c2")
    assert c2["chart_is_clean"] and c2["code_description"] == "Irritable bowel syndrome without diarrhea"
    c6 = next(f for f in ea["false_positives"] if f["note_id"] == "c6")
    assert c6["pattern"] == "type confusion: gold is missing_required_element for this code"
    assert {x["note_id"] for x in ea["missed_errors"]} == {"c4", "c6"}
    assert [x["note_id"] for x in ea["level_errors"]] == ["c4"]
    assert [x["note_id"] for x in ea["ungrounded_findings"]] == ["c4"]
