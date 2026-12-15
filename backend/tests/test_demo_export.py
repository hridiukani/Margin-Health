"""Demo export: one JSON file from saved runs and reports, dev charts only, no prompt text."""

import json

from margin.demo import data as d
from margin.demo.export import build_export
from tests.test_demo_data import NOTE, runs, review  # noqa: F401  (runs is a fixture)


def test_export_has_every_dev_chart_with_api_shaped_entries(runs, tmp_path):  # noqa: F811
    key = runs("agent-v3a", [(NOTE, review(NOTE))])
    (tmp_path / "reports").mkdir()
    out = build_export(key, tmp_path / "reports")

    assert out["split"] == "dev" and out["run"]["run_key"] == key and "system_prompt" not in out["run"]
    assert [c["note_id"] for c in out["charts"]] == [c["note_id"] for c in d.list_charts()]
    entry = next(c for c in out["charts"] if c["note_id"] == NOTE["note_id"])
    assert entry["chart"] == d.get_chart(NOTE["note_id"])
    assert entry["review"]["available"] and entry["review"]["review"]["source"] == "saved"
    assert "scoring" in entry["answer_key"]  # scored against the saved review
    other = next(c for c in out["charts"] if c["note_id"] != NOTE["note_id"])
    assert other["review"]["available"] is False and "scoring" not in other["answer_key"]
    assert out["evals"]["columns"] == []
    assert "system_prompt" not in json.dumps(out)
