"""Build, render, and save eval reports (JSON + markdown + terminal table)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from margin.data.datasets import REPO_ROOT
from margin.data.schema import IssueType
from margin.evals import metrics
from margin.evals.pricing import estimate_cost

REPORTS_DIR = REPO_ROOT / "evals" / "results"


def build_report(
    meta: dict[str, Any],
    pairs: list,
    records: dict[str, dict[str, Any]],
    chart_info: dict[str, int],
    per_chart_usage: dict[str, dict[str, Any]],
    *,
    limit: int | None = None,
    split: str | None = None,
    describe: Callable[[str | None], str | None] = lambda code: None,
    cost_fn=estimate_cost,
) -> dict[str, Any]:
    """Score finished charts. pairs are the selected (note, label) pairs; records the saved per-chart results."""
    from margin.evals.runner import is_current

    scored, failed, pending, stale = [], [], [], []
    for note, label in pairs:
        rec = records.get(note["note_id"])
        if rec is not None and rec["status"] == "ok" and not is_current(rec, note):
            stale.append(note["note_id"])  # reviewed an older version of this note or claim
            pending.append(note["note_id"])
        elif rec is None:
            pending.append(note["note_id"])
        elif rec["status"] == "ok":
            scored.append((rec["review"], label))
        else:
            failed.append({"note_id": note["note_id"], "error": rec.get("error")})
    scored_ids = [r["note_id"] for r, _ in scored]
    prompt_versions = sorted({r["prompt_version"] for r, _ in scored}) or [meta["prompt_version"]]
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "run": {
            "run_key": meta["run_key"],
            "run_uid": meta["run_uid"],
            "dataset": meta["dataset"],
            "subset": meta["subset"],
            "limit": limit,
            "split": split,
            "provider": meta["provider"],
            "model": meta["model"],
            "prompt_version": ", ".join(prompt_versions),
            "prompt_fingerprint": meta.get("prompt_fingerprint"),
        },
        "charts": {
            **chart_info,
            "scored": len(scored),
            "failed": len(failed),
            "pending": len(pending),
            "stale": len(stale),
            "complete": not pending and not failed,
            "with_issues": sum(1 for _, l in scored if l["issues"]),
            "clean": sum(1 for _, l in scored if not l["issues"]),
        },
        "metrics": {
            "chart_flags": metrics.chart_flags(scored),
            "by_issue_type": metrics.by_issue_type(scored),
            "em_level": metrics.em_level(scored),
            "icd10": metrics.icd10_codes(scored),
            "grounding": metrics.grounding(scored),
            "usage": metrics.usage(per_chart_usage, scored_ids, cost_fn),
        },
        "failed_charts": failed,
        "pending_charts": pending,
        "stale_charts": stale,
        "error_analysis": metrics.error_analysis(scored, describe),
    }


# --- formatting --------------------------------------------------------------


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


def num(x: float | None, fmt: str = ",.0f") -> str:
    return "n/a" if x is None else format(x, fmt)


def usd(x: float | None, digits: int = 5) -> str:
    return "n/a" if x is None else f"${x:.{digits}f}"


def _table(headers: list[str], rows: list[list[str]], markdown: bool) -> list[str]:
    if markdown:
        return ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|",
                *["| " + " | ".join(r) + " |" for r in rows]]
    widths = [max(len(str(c)) for c in col) for col in zip(headers, *rows)]
    line = lambda cells: "  ".join(c.ljust(w) if i == 0 else c.rjust(w) for i, (c, w) in enumerate(zip(cells, widths)))
    return [line(headers), "  ".join("-" * w for w in widths), *[line(r) for r in rows]]


def _summary_rows(report: dict[str, Any]) -> list[list[str]]:
    m, c = report["metrics"], report["charts"]
    f, lvl, icd, g, u = m["chart_flags"], m["em_level"], m["icd10"], m["grounding"], m["usage"]
    return [
        ["Chart flag precision", pct(f["precision"]), f"TP {f['tp']}, FP {f['fp']}"],
        ["Chart flag recall", pct(f["recall"]), f"FN {f['fn']}"],
        ["Chart flag F1", pct(f["f1"]), ""],
        ["False flag rate (clean)", pct(f["false_flag_rate"]), f"{f['fp']} of {f['clean_charts']} clean charts"],
        ["E/M level accuracy", pct(lvl["accuracy"]), f"{lvl['correct']}/{lvl['total']}; high {lvl['recommended_too_high']}, low {lvl['recommended_too_low']}"],
        ["ICD-10 precision", pct(icd["precision"]), f"category {pct(icd['category_precision'])}"],
        ["ICD-10 recall", pct(icd["recall"]), f"category {pct(icd['category_recall'])}"],
        ["Grounding rate", pct(g["rate"]), f"{g['grounded']}/{g['quoted_findings']} quoted findings"],
        ["Tokens per chart", num(u.get("tokens_per_chart")),
         f"in {num(u.get('input_tokens_per_chart'))}, out {num(u.get('output_tokens_per_chart'))}"],
        ["Latency p50 / p95", f"{num(u.get('latency_p50_s'), '.1f')}s / {num(u.get('latency_p95_s'), '.1f')}s", ""],
        ["Cost per chart", usd(u.get("cost_per_chart_usd")), f"{usd(u.get('cost_per_1000_charts_usd'), 2)} per 1,000"],
    ]


def _type_rows(report: dict[str, Any]) -> list[list[str]]:
    by_type = report["metrics"]["by_issue_type"]
    return [[t, str(by_type[t]["gold"]), str(by_type[t]["predicted"]), pct(by_type[t]["recall"]), pct(by_type[t]["precision"])]
            for t in IssueType.ALL]


def _header_lines(report: dict[str, Any]) -> list[str]:
    r, c = report["run"], report["charts"]
    lines = [
        f"Dataset: {r['dataset']}   Subset: {r.get('split') or r['subset'] or 'all'}   Limit: {r['limit'] or 'none'}",
        f"Model: {r['model']} ({r['provider']})   Prompt: {r['prompt_version']}"
        + (f" ({r['prompt_fingerprint']})" if r.get("prompt_fingerprint") else ""),
    ]
    if "verified" in c:
        lines.append(f"ACI verified charts: {c['verified']} of {c['in_dataset']} (results cover verified charts only)")
    lines.append(f"Charts scored: {c['scored']} of {c['selected']} selected "
                 f"({c['with_issues']} with an issue, {c['clean']} clean); failed {c['failed']}, pending {c['pending']}"
                 + (f" (incl. {c['stale']} stale: note or claim changed since review)" if c.get("stale") else ""))
    if not c["complete"]:
        lines.append("PARTIAL RUN: rerun the same command to finish the remaining charts.")
    return lines


def render_table(report: dict[str, Any]) -> str:
    """Plain-text summary for the terminal."""
    out = [f"Eval {report['run']['run_key']}", *_header_lines(report), ""]
    out += _table(["Metric", "Value", "Detail"], _summary_rows(report), markdown=False)
    out += ["", *_table(["Error type", "Gold", "Flagged", "Recall", "Precision"], _type_rows(report), markdown=False)]
    ea = report["error_analysis"]
    out += ["", f"Error analysis: {len(ea['false_positives'])} false positives, {len(ea['missed_errors'])} missed errors, "
                f"{len(ea['level_errors'])} level errors, {len(ea['ungrounded_findings'])} ungrounded findings (see markdown report)"]
    return "\n".join(out)


def _code(code: str | None, desc: str | None) -> str:
    if not code:
        return ""
    return f"{code} ({desc})" if desc else code


def _cell(text: Any) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ")


def render_markdown(report: dict[str, Any]) -> str:
    r, ea = report["run"], report["error_analysis"]
    out = [f"# Eval: {r['dataset']} / {r.get('split') or r['subset'] or 'all'} / {r['model']} / {r['prompt_version']}", "",
           f"Generated {report['generated_at']}. Run key `{r['run_key']}`.", ""]
    out += [f"- {line}" for line in _header_lines(report)]
    out += ["", "## Summary", "", *_table(["Metric", "Value", "Detail"], _summary_rows(report), markdown=True)]
    out += ["", "## Per error type", "", *_table(["Error type", "Gold", "Flagged", "Recall", "Precision"], _type_rows(report), markdown=True)]

    out += ["", "## Error analysis", "", f"### False positives ({len(ea['false_positives'])})", ""]
    if ea["false_positives"]:
        out += _table(["Chart", "Type", "Code", "Clean chart", "Pattern", "Explanation", "Evidence"],
                      [[fp["note_id"], fp["type"], _cell(_code(fp["code"], fp["code_description"])),
                        "yes" if fp["chart_is_clean"] else "no", _cell(fp["pattern"]), _cell(fp["explanation"]),
                        _cell(fp["evidence"])] for fp in ea["false_positives"]], markdown=True)
    else:
        out.append("None.")
    out += ["", f"### Missed errors ({len(ea['missed_errors'])})", ""]
    if ea["missed_errors"]:
        out += _table(["Chart", "Gold type", "Code", "Expected", "Agent level", "Agent findings"],
                      [[m["note_id"], m["type"], _cell(_code(m["code"], m["code_description"])), _cell(m["expected"]),
                        m["agent_em_level"], _cell("; ".join(m["agent_findings"]) or "none")] for m in ea["missed_errors"]],
                      markdown=True)
    else:
        out.append("None.")
    out += ["", f"### E/M level errors ({len(ea['level_errors'])})", ""]
    if ea["level_errors"]:
        mdm = lambda d: f"{d['problems']}/{d['data']}/{d['risk']}"
        out += _table(["Chart", "Gold", "Agent", "Gold MDM (P/D/R)", "Agent MDM (P/D/R)"],
                      [[e["note_id"], e["gold"], e["agent"], mdm(e["gold_mdm"]), mdm(e["agent_mdm"])] for e in ea["level_errors"]],
                      markdown=True)
    else:
        out.append("None.")
    out += ["", f"### Ungrounded findings ({len(ea['ungrounded_findings'])})", ""]
    if ea["ungrounded_findings"]:
        out += _table(["Chart", "Type", "Code", "Quote"],
                      [[u["note_id"], u["type"], _cell(u["code"]), _cell(u["evidence"])] for u in ea["ungrounded_findings"]],
                      markdown=True)
    else:
        out.append("None.")
    if report["failed_charts"]:
        out += ["", f"### Failed charts ({len(report['failed_charts'])})", ""]
        out += [f"- {f['note_id']}: {_cell(f['error'])}" for f in report["failed_charts"]]
    return "\n".join(out) + "\n"


def save_report(report: dict[str, Any], out_dir: Path = REPORTS_DIR) -> tuple[Path, Path]:
    """Write <timestamp>_<run_key>.json and .md; returns both paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    split = report["run"].get("split")
    base = f"{stamp}_{report['run']['run_key']}" + (f"_{split}" if split else "")  # run keys can contain dots, so no with_suffix
    json_path, md_path = out_dir / f"{base}.json", out_dir / f"{base}.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path
