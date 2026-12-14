"""Score agent reviews against gold labels. Pure functions, no I/O.

Matching rules:
- A finding "counts" as a prediction only if it is not ungrounded; ungrounded
  findings cannot flag a chart, so they cannot count as hits either.
- A finding matches a gold issue when the types are equal and, for code issues,
  the ICD-10-CM codes are equal. Level issues match on type alone.
"""

from __future__ import annotations

import math
from typing import Any

from margin.data.mdm import EM_CODES
from margin.data.schema import IssueType

Pair = tuple[dict[str, Any], dict[str, Any]]  # (review, label)


def ratio(num: int, den: int) -> float | None:
    return num / den if den else None


def prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    p, r = ratio(tp, tp + fp), ratio(tp, tp + fn)
    f1 = 2 * p * r / (p + r) if p is not None and r is not None and (p + r) > 0 else None
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}


def percentile(values: list[float], q: float) -> float | None:
    """Linear-interpolation percentile (numpy's default), q in [0, 100]."""
    if not values:
        return None
    xs = sorted(values)
    k = (len(xs) - 1) * q / 100
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def counted_findings(review: dict[str, Any]) -> list[dict[str, Any]]:
    return [f for f in review["findings"] if f["grounding"] != "ungrounded"]


def finding_matches(finding: dict[str, Any], issue: dict[str, Any]) -> bool:
    if finding["type"] != issue["type"]:
        return False
    return issue["type"] in IssueType.LEVEL_ISSUES or finding.get("code") == issue.get("code")


def match_chart(review: dict[str, Any], label: dict[str, Any]) -> dict[str, list]:
    """Pair counted findings with gold issues (each used at most once)."""
    unmatched_issues = list(label["issues"])
    tp, fp = [], []
    for f in counted_findings(review):
        hit = next((i for i in unmatched_issues if finding_matches(f, i)), None)
        if hit is None:
            fp.append(f)
        else:
            tp.append((f, hit))
            unmatched_issues.remove(hit)
    return {"tp": tp, "fp": fp, "fn": unmatched_issues}


def _issue_code(issue: dict[str, Any]) -> str | None:
    return issue.get("code") or issue.get("billed")


# --- metric groups ----------------------------------------------------------


def chart_flags(pairs: list[Pair]) -> dict[str, Any]:
    tp = fp = fn = tn = 0
    for review, label in pairs:
        predicted, actual = review["verdict"] == "flag", bool(label["issues"])
        tp += predicted and actual
        fp += predicted and not actual
        fn += not predicted and actual
        tn += not predicted and not actual
    return {**prf(tp, fp, fn), "tn": tn, "clean_charts": fp + tn, "false_flag_rate": ratio(fp, fp + tn)}


def by_issue_type(pairs: list[Pair]) -> dict[str, dict[str, Any]]:
    out = {}
    matches = [match_chart(r, l) for r, l in pairs]
    for t in IssueType.ALL:
        tp = sum(1 for m in matches for f, _ in m["tp"] if f["type"] == t)
        fp = sum(1 for m in matches for f in m["fp"] if f["type"] == t)
        fn = sum(1 for m in matches for i in m["fn"] if i["type"] == t)
        out[t] = {**prf(tp, fp, fn), "gold": tp + fn, "predicted": tp + fp}
    return out


def em_level(pairs: list[Pair]) -> dict[str, Any]:
    correct = over = under = off_by_one = 0
    for review, label in pairs:
        rec, gold = EM_CODES.index(review["recommended_em_level"]), EM_CODES.index(label["correct_em_level"])
        correct += rec == gold
        over += rec > gold
        under += rec < gold
        off_by_one += abs(rec - gold) == 1
    return {"accuracy": ratio(correct, len(pairs)), "correct": correct, "total": len(pairs),
            "recommended_too_high": over, "recommended_too_low": under, "off_by_one": off_by_one}


def icd10_codes(pairs: list[Pair]) -> dict[str, Any]:
    """Micro-averaged over charts, at full-code and 3-character category level."""
    tp = fp = fn = ctp = cfp = cfn = 0
    for review, label in pairs:
        pred, gold = set(review["recommended_icd10"]), set(label["supported_icd10"])
        tp, fp, fn = tp + len(pred & gold), fp + len(pred - gold), fn + len(gold - pred)
        pc, gc = {c.split(".")[0] for c in pred}, {c.split(".")[0] for c in gold}
        ctp, cfp, cfn = ctp + len(pc & gc), cfp + len(pc - gc), cfn + len(gc - pc)
    category = prf(ctp, cfp, cfn)
    return {**prf(tp, fp, fn), "category_precision": category["precision"], "category_recall": category["recall"]}


def grounding(pairs: list[Pair]) -> dict[str, Any]:
    """Share of quoted findings whose evidence quote is found in the note."""
    counts = {"grounded": 0, "ungrounded": 0, "not_applicable": 0}
    for review, _ in pairs:
        for f in review["findings"]:
            if f.get("source", "model") == "model":
                counts[f["grounding"]] += 1
    quoted = counts["grounded"] + counts["ungrounded"]
    return {**counts, "quoted_findings": quoted, "rate": ratio(counts["grounded"], quoted)}


def usage(per_chart: dict[str, dict[str, Any]], note_ids: list[str], cost_fn) -> dict[str, Any]:
    """Tokens, latency, and cost per chart, from call-log totals keyed by note ID.

    cost_fn(model, input_tokens, output_tokens) -> USD or None.
    """
    rows = [per_chart[i] for i in note_ids if i in per_chart]
    if not rows:
        return {"charts_with_usage": 0}
    n = len(rows)
    inp, out = sum(r["input_tokens"] for r in rows), sum(r["output_tokens"] for r in rows)
    latencies = [r["latency_s"] for r in rows]
    costs = [cost_fn(r["model"], r["input_tokens"], r["output_tokens"]) for r in rows]
    priced = all(c is not None for c in costs)
    total_cost = sum(costs) if priced else None
    return {
        "charts_with_usage": n,
        "calls": sum(r["calls"] for r in rows),
        "input_tokens": inp,
        "output_tokens": out,
        "tokens_per_chart": (inp + out) / n,
        "input_tokens_per_chart": inp / n,
        "output_tokens_per_chart": out / n,
        "latency_p50_s": percentile(latencies, 50),
        "latency_p95_s": percentile(latencies, 95),
        "total_cost_usd": total_cost,
        "cost_per_chart_usd": total_cost / n if priced else None,
        "cost_per_1000_charts_usd": total_cost / n * 1000 if priced else None,
    }


# --- error analysis ----------------------------------------------------------


def error_analysis(pairs: list[Pair], describe=lambda code: None) -> dict[str, list[dict[str, Any]]]:
    """Every false positive, missed error, level error, and ungrounded finding, by chart."""
    false_positives, missed, level_errors, ungrounded = [], [], [], []
    for review, label in pairs:
        nid = review["note_id"]
        m = match_chart(review, label)
        gold_by_code = {_issue_code(i): i for i in label["issues"]}
        for f in m["fp"]:
            same_code = gold_by_code.get(f.get("code"))
            false_positives.append({
                "note_id": nid,
                "type": f["type"],
                "code": f.get("code"),
                "code_description": describe(f.get("code")),
                "explanation": f["explanation"],
                "evidence": f["evidence"],
                "source": f.get("source", "model"),
                "chart_is_clean": not label["issues"],
                "pattern": (f"type confusion: gold is {same_code['type']} for this code"
                            if same_code and same_code["type"] != f["type"] else None),
            })
        for issue in m["fn"]:
            missed.append({
                "note_id": nid,
                "type": issue["type"],
                "code": _issue_code(issue),
                "code_description": describe(issue.get("code")),
                "expected": issue.get("expected"),
                "agent_findings": [f"{f['type']} {f.get('code')} ({f['grounding']})" for f in review["findings"]],
                "agent_em_level": review["recommended_em_level"],
            })
        if review["recommended_em_level"] != label["correct_em_level"]:
            level_errors.append({
                "note_id": nid,
                "gold": label["correct_em_level"],
                "agent": review["recommended_em_level"],
                "agent_mdm": review["mdm"],
                "gold_mdm": {k: label["mdm"][k] for k in ("problems", "data", "risk")},
            })
        for f in review["findings"]:
            if f["grounding"] == "ungrounded":
                ungrounded.append({"note_id": nid, "type": f["type"], "code": f.get("code"), "evidence": f["evidence"]})
    return {"false_positives": false_positives, "missed_errors": missed, "level_errors": level_errors,
            "ungrounded_findings": ungrounded}
