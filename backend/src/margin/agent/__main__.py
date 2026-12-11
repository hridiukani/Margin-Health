"""Review charts from the command line.

    uv run python -m margin.agent --dataset stress --id syn-0001
    uv run python -m margin.agent --dataset aci --id D2N002 --model openai/gpt-oss-20b
    uv run python -m margin.agent --dataset stress --id syn-0001 syn-0002 --show-label --out ../results/agent.jsonl
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from margin.agent.review import AgentOutputError, review_note
from margin.data.datasets import load_dataset
from margin.data.schema import DATASETS
from margin.llm.provider import REASONING_EFFORTS, DailyLimitError, LLMError, get_provider


def _label_summary(label: dict) -> dict:
    return {
        "correct_em_level": label["correct_em_level"],
        "supported_icd10": label["supported_icd10"],
        "issues": [{k: v for k, v in i.items() if k in ("type", "code", "billed", "expected")} for i in label["issues"]],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Review a chart's submitted claim against its note.")
    parser.add_argument("--dataset", choices=DATASETS, required=True)
    parser.add_argument("--id", nargs="+", required=True, dest="ids", help="note ID(s) to review")
    parser.add_argument("--model", help="override AGENT_MODEL / LLM_MODEL for this run")
    parser.add_argument("--reasoning-effort", choices=REASONING_EFFORTS, help="gpt-oss reasoning effort")
    parser.add_argument("--show-label", action="store_true", help="also print the gold label (for development)")
    parser.add_argument("--out", type=Path, help="append each review as a JSON line to this file")
    args = parser.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    try:
        pairs = {note["note_id"]: (note, label) for note, label in load_dataset(args.dataset)}
        llm = get_provider(role="agent", model=args.model, reasoning_effort=args.reasoning_effort)
    except (FileNotFoundError, ValueError, LLMError) as e:
        sys.exit(f"error: {e}")
    missing = [i for i in args.ids if i not in pairs]
    if missing:
        sys.exit(f"error: not in the {args.dataset} dataset: {', '.join(missing)}")

    print(f"Reviewing {len(args.ids)} chart(s) from {args.dataset} with {llm.name} / {llm.model}", file=sys.stderr)
    done = 0
    for note_id in args.ids:
        note, label = pairs[note_id]
        try:
            review = review_note(llm, note, dataset=args.dataset)
        except DailyLimitError as e:
            print(f"Stopped: daily limit reached after {done}/{len(args.ids)} charts. {e}", file=sys.stderr)
            sys.exit(2)
        except (AgentOutputError, LLMError) as e:
            print(f"FAILED {note_id}: {e}", file=sys.stderr)
            continue
        done += 1
        output = review.model_dump(mode="json")
        if args.show_label:
            output = {"review": output, "gold_label": _label_summary(label)}
        print(json.dumps(output, indent=2, ensure_ascii=False))
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(review.model_dump(mode="json"), ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
