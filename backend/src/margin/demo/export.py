"""Export the demo data to one JSON file for the frontend: `uv run python -m margin.demo.export`.

Reads only saved files (stress dev charts, the demo run's saved reviews, saved eval
reports); it never calls a model. Each chart entry has the same shapes as the
/api/demo endpoints, so the frontend reads the file and the API the same way.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from margin.data.datasets import REPO_ROOT
from margin.demo import data
from margin.demo.api import DISCLAIMER

DEFAULT_OUT = REPO_ROOT / "frontend" / "demo" / "demo.json"


def build_export(run_key: str | None = None, reports_dir: Path | None = None) -> dict[str, Any]:
    run_key = run_key or data.resolve_demo_run()
    run = data.demo_run_info(run_key)
    if run:
        run = {k: v for k, v in run.items() if k != "system_prompt"}
    charts = []
    for c in data.list_charts():
        note_id = c["note_id"]
        raw = data.raw_saved_review(note_id, run_key)
        charts.append({
            "note_id": note_id,
            "chief_complaint": c["chief_complaint"],
            "age": c["age"],
            "sex": c["sex"],
            "chart": data.get_chart(note_id),
            "review": data.saved_review(note_id, run_key),
            "answer_key": data.answer_key(note_id, raw),
        })
    return {
        "schema": 1,
        "dataset": data.DATASET,
        "split": data.SPLIT,
        "disclaimer": DISCLAIMER,
        "run": run,
        "charts": charts,
        "evals": data.eval_summary(reports_dir),
    }


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m margin.demo.export", description=__doc__.splitlines()[0])
    parser.add_argument("--run", help="saved run key (default: DEMO_RUN, else the most complete dev run)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    from margin.llm.provider import load_dotenv

    load_dotenv()  # DEMO_RUN
    export = build_export(args.run)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(export, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    shown = sum(c["review"]["available"] for c in export["charts"])
    print(f"Wrote {args.out} ({args.out.stat().st_size / 1024:.0f} KB): {len(export['charts'])} dev charts, "
          f"{shown} with a saved review from {export['run']['run_key'] if export['run'] else 'no run'}")


if __name__ == "__main__":
    main()
