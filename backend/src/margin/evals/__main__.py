"""Run the review agent over a dataset and score it against the gold labels.

    uv run python -m margin.evals --dataset stress --limit 5
    uv run python -m margin.evals --dataset aci --eval-subset
    uv run python -m margin.evals --dataset stress --model openai/gpt-oss-20b
    uv run python -m margin.evals --dataset stress --limit 5 --report-only   # re-score saved results, no LLM calls
    uv run python -m margin.evals --dataset stress --split dev               # dev half only (test is held out)

Rerunning the same command resumes: finished charts are skipped. On Groq's
daily limit the run stops (exit code 2) and the report marks it partial.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from margin.agent.prompt import DEFAULT_PROMPT_VERSION, PROMPTS
from margin.data.schema import DATASETS
from margin.evals import report as rep
from margin.evals.runner import RunConfig, RunStore, code_descriptions, run_eval, select_charts, usage_from_call_log
from margin.llm.provider import DEFAULT_CALL_LOG, DEFAULT_MODELS, REASONING_EFFORTS, LLMError, get_provider, load_dotenv, resolve_model


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the review agent against gold labels.")
    parser.add_argument("--dataset", choices=DATASETS, required=True)
    parser.add_argument("--eval-subset", action="store_true", help="the fixed 50-chart ACI eval subset")
    parser.add_argument("--split", choices=("dev", "test"),
                        help="stress dev or held-out test half; shares saved results with the full stress run")
    parser.add_argument("--limit", type=int, help="only the first N selected charts")
    parser.add_argument("--model", help="override AGENT_MODEL / LLM_MODEL")
    parser.add_argument("--prompt", choices=sorted(PROMPTS), default=DEFAULT_PROMPT_VERSION,
                        help=f"agent prompt version (default {DEFAULT_PROMPT_VERSION})")
    parser.add_argument("--reasoning-effort", choices=REASONING_EFFORTS, help="gpt-oss reasoning effort")
    parser.add_argument("--fresh", action="store_true", help="archive saved results for this run and start over")
    parser.add_argument("--report-only", action="store_true", help="score saved results without calling the LLM")
    parser.add_argument("--run", metavar="RUN_KEY",
                        help="resume or report on this saved run (a file stem in results/evals/runs/), "
                             "using the prompt text saved with it")
    parser.add_argument("--out-dir", type=Path, default=rep.REPORTS_DIR, help="where to write the reports")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    if args.eval_subset and args.dataset != "aci":
        sys.exit("error: --eval-subset applies to --dataset aci only")
    if args.split and args.dataset != "stress":
        sys.exit("error: --split applies to --dataset stress only")
    if args.limit is not None and args.limit < 1:
        sys.exit("error: --limit must be at least 1")

    if args.run and args.fresh:
        sys.exit("error: --fresh starts a new run; it can't be combined with --run")
    subset = "eval" if args.eval_subset else None
    try:
        # --split filters charts but not the run key, so both halves reuse one saved run
        pairs, info = select_charts(args.dataset, subset=subset or args.split, limit=args.limit)
        saved = RunStore.open_existing(args.run) if args.run else None
        if saved and (saved.config.dataset, saved.config.subset) != (args.dataset, subset):
            raise ValueError(f"run {args.run!r} is for {saved.config.dataset}/{saved.config.subset or 'all'}")
        if args.report_only:
            load_dotenv()
            provider_name = (os.environ.get("LLM_PROVIDER") or "").strip().lower()
            if provider_name not in DEFAULT_MODELS:
                raise LLMError(f"LLM_PROVIDER must be one of {sorted(DEFAULT_MODELS)}, got {provider_name!r}")
            llm, model, call_log = None, resolve_model(provider_name, "agent", args.model), _call_log_path()
        else:
            # a resumed run keeps its own model
            llm = get_provider(role="agent", model=saved.config.model if saved else args.model,
                               reasoning_effort=args.reasoning_effort)
            provider_name, model, call_log = llm.name, llm.model, llm.call_log or DEFAULT_CALL_LOG
        store = saved or RunStore(RunConfig(dataset=args.dataset, subset=subset, provider=provider_name, model=model,
                                            prompt_version=args.prompt))
        if args.report_only and not store.exists():
            raise FileNotFoundError(f"no saved run {store.config.run_key!r} to report on")
        meta = store.start(fresh=args.fresh and not args.report_only)
    except (FileNotFoundError, ValueError, LLMError) as e:
        sys.exit(f"error: {e}")
    if not pairs:
        sys.exit(f"error: no charts to evaluate ({info})" +
                 ("; ACI charts need a verified reference coding first" if args.dataset == "aci" else ""))

    status = {"stopped": None}
    if not args.report_only:
        print(f"Evaluating {len(pairs)} {args.dataset} chart(s) with {provider_name} / {model}, prompt "
              f"{meta['prompt_version']} ({meta['prompt_fingerprint']}) (run {meta['run_key']}, results in {store.path})",
              file=sys.stderr)
        status = run_eval(llm, pairs, store, meta["run_uid"], log=lambda msg: print(msg, file=sys.stderr),
                          system_prompt=meta["system_prompt"])

    report = rep.build_report(meta, pairs, store.load(), info, usage_from_call_log(meta["run_uid"], call_log),
                              limit=args.limit, split=args.split, describe=code_descriptions().get)
    json_path, md_path = rep.save_report(report, args.out_dir)
    print(rep.render_table(report))
    print(f"\nReports: {json_path}\n         {md_path}")
    if status["stopped"] == "daily_limit":
        c = report["charts"]
        print(f"\nStopped on the daily limit: {c['scored']}/{c['selected']} charts done, {c['pending']} remaining. "
              "Rerun the same command tomorrow to resume.", file=sys.stderr)
        sys.exit(2)


def _call_log_path() -> Path:
    path = os.environ.get("LLM_CALL_LOG", "").strip()
    return Path(path) if path else DEFAULT_CALL_LOG


if __name__ == "__main__":
    main()
