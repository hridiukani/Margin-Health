"""Compare two saved eval runs on the same charts, and list charts that got worse.

    uv run python -m margin.evals.compare --dataset stress --split dev --base agent-v2 --new agent-v3

--base / --new take a prompt version (resolved to its current text, model from
--model or AGENT_MODEL) or a full run key (a file stem in results/evals/runs/),
which is how to refer to a run of an older wording of a version.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from margin.data.datasets import load_dataset
from margin.data.jsonl import read_jsonl
from margin.data.mdm import EM_CODES
from margin.evals import metrics
from margin.evals.report import REPORTS_DIR, _table, pct
from margin.evals.runner import RunConfig, is_current

LEVEL_WORSE, FLAG_WORSE, NEW_FP, NEW_MISS = "level", "flag", "new false positive", "new miss"


def summarize(pairs: list) -> dict[str, Any]:
    flags, lvl = metrics.chart_flags(pairs), metrics.em_level(pairs)
    return {
        "charts": len(pairs),
        "level_accuracy": lvl["accuracy"],
        "level_correct": lvl["correct"],
        "too_low": lvl["recommended_too_low"],
        "too_high": lvl["recommended_too_high"],
        "clean_flagged": flags["fp"],
        "clean_charts": flags["clean_charts"],
        "false_flag_rate": flags["false_flag_rate"],
        "flag_precision": flags["precision"],
        "flag_recall": flags["recall"],
        "flag_f1": flags["f1"],
    }


def _flagged(review: dict[str, Any]) -> bool:
    return bool(metrics.counted_findings(review))


def chart_change(base: dict[str, Any], new: dict[str, Any], label: dict[str, Any]) -> dict[str, list[str]]:
    """Reasons a chart got worse and better from base to new."""
    worse, better = [], []
    gold = EM_CODES.index(label["correct_em_level"])
    b_off = abs(EM_CODES.index(base["recommended_em_level"]) - gold)
    n_off = abs(EM_CODES.index(new["recommended_em_level"]) - gold)
    level_note = f"{base['recommended_em_level']} -> {new['recommended_em_level']} (gold {label['correct_em_level']})"
    if n_off > b_off:
        worse.append(f"{LEVEL_WORSE}: {level_note}")
    elif n_off < b_off:
        better.append(f"{LEVEL_WORSE}: {level_note}")

    has_issue = bool(label["issues"])
    b_ok, n_ok = _flagged(base) == has_issue, _flagged(new) == has_issue
    flag_note = "clean chart now flagged" if not has_issue else "error chart now passed"
    if b_ok and not n_ok:
        worse.append(f"{FLAG_WORSE}: {flag_note}")
    elif n_ok and not b_ok:
        better.append(f"{FLAG_WORSE}: " + ("clean chart now passes" if not has_issue else "error chart now flagged"))

    bm, nm = metrics.match_chart(base, label), metrics.match_chart(new, label)
    key = lambda f: (f["type"], f.get("code"))
    b_fp, n_fp = {key(f) for f in bm["fp"]}, {key(f) for f in nm["fp"]}
    b_fn, n_fn = {key(i) for i in bm["fn"]}, {key(i) for i in nm["fn"]}
    worse += [f"{NEW_FP}: {t} {c or ''}".rstrip() for t, c in sorted(n_fp - b_fp, key=str)]
    worse += [f"{NEW_MISS}: {t} {c or ''}".rstrip() for t, c in sorted(n_fn - b_fn, key=str)]
    better += [f"fixed false positive: {t} {c or ''}".rstrip() for t, c in sorted(b_fp - n_fp, key=str)]
    better += [f"now caught: {t} {c or ''}".rstrip() for t, c in sorted(b_fn - n_fn, key=str)]
    return {"worse": worse, "better": better}


def compare(base_records: dict, new_records: dict, pairs: list) -> dict[str, Any]:
    """pairs are (note, label); only charts both runs reviewed successfully, from the current note
    and claim, are compared."""
    ok = lambda recs, n: is_current(recs.get(n["note_id"]), n)
    common = [(n, l) for n, l in pairs if ok(base_records, n) and ok(new_records, n)]
    base_pairs = [(base_records[n["note_id"]]["review"], l) for n, l in common]
    new_pairs = [(new_records[n["note_id"]]["review"], l) for n, l in common]
    changes = {}
    for (n, label), (b, _), (r, _) in zip(common, base_pairs, new_pairs):
        c = chart_change(b, r, label)
        if c["worse"] or c["better"]:
            changes[n["note_id"]] = c
    return {
        "compared": len(common),
        "skipped": len(pairs) - len(common),
        "base": summarize(base_pairs),
        "new": summarize(new_pairs),
        "worse": {i: c["worse"] for i, c in changes.items() if c["worse"]},
        "better": {i: c["better"] for i, c in changes.items() if c["better"]},
    }


def render(result: dict[str, Any], base_name: str, new_name: str, markdown: bool = False) -> str:
    b, n = result["base"], result["new"]
    def row(name, key, fmt=pct):
        delta = None if b[key] is None or n[key] is None else n[key] - b[key]
        d = "n/a" if delta is None else (f"{delta * 100:+.1f} pts" if fmt is pct else f"{delta:+d}")
        return [name, fmt(b[key]), fmt(n[key]), d]
    count = lambda x: str(x)
    rows = [
        row("E/M level accuracy", "level_accuracy"),
        row("Leveled too low", "too_low", count),
        row("Leveled too high", "too_high", count),
        row(f"Clean charts flagged (of {n['clean_charts']})", "clean_flagged", count),
        row("Flag precision", "flag_precision"),
        row("Flag recall", "flag_recall"),
        row("Flag F1", "flag_f1"),
    ]
    out = [f"{base_name}  vs  {new_name}   ({result['compared']} charts compared, {result['skipped']} skipped)", ""]
    out += _table(["Metric", "Base", "New", "Change"], rows, markdown=markdown)
    for title, key in (("Charts that got worse", "worse"), ("Charts that got better", "better")):
        out += ["", f"{title} ({len(result[key])}):"]
        out += [f"- {i}: " + "; ".join(reasons) for i, reasons in sorted(result[key].items())] or ["- none"]
    return "\n".join(out)


def resolve_run(ref: str, dataset: str, model: str, runs_dir: Path) -> Path:
    path = runs_dir / f"{ref}.jsonl"
    if path.exists():
        return path
    key = RunConfig(dataset=dataset, subset=None, provider="", model=model, prompt_version=ref).run_key
    path = runs_dir / f"{key}.jsonl"
    if not path.exists():
        raise FileNotFoundError(f"no saved run {key!r} for {ref!r}")
    return path


def main(argv: list[str] | None = None) -> None:
    from margin.evals import runner
    from margin.llm.provider import load_dotenv, resolve_model
    import os

    parser = argparse.ArgumentParser(description="Compare two saved eval runs chart by chart.")
    parser.add_argument("--dataset", choices=("stress",), default="stress")
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--base", required=True, help="prompt version or run key")
    parser.add_argument("--new", required=True, help="prompt version or run key")
    parser.add_argument("--model", help="model of both runs (default AGENT_MODEL)")
    parser.add_argument("--out-dir", type=Path, default=REPORTS_DIR)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    load_dotenv()
    model = resolve_model((os.environ.get("LLM_PROVIDER") or "groq").strip().lower(), "agent", args.model)
    try:
        base_path = resolve_run(args.base, args.dataset, model, runner.RUNS_DIR)
        new_path = resolve_run(args.new, args.dataset, model, runner.RUNS_DIR)
    except (FileNotFoundError, ValueError) as e:
        sys.exit(f"error: {e}")
    latest = lambda p: {r["note_id"]: r for r in read_jsonl(p)}
    result = compare(latest(base_path), latest(new_path), load_dataset(args.dataset, subset=args.split))
    names = (base_path.stem, new_path.stem)
    print(render(result, *names))
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out = args.out_dir / f"{datetime.now():%Y%m%d-%H%M%S}_compare_{args.split}_{names[0]}_vs_{names[1]}.md"
    out.write_text(f"# Compare on {args.dataset} {args.split}\n\n" + render(result, *names, markdown=True) + "\n", encoding="utf-8")
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
