"""Agent CLI on the real stress dataset with a mocked LLM."""

import json

import pytest

from margin.agent import __main__ as cli
from margin.data.datasets import load_dataset
from margin.llm.provider import BaseProvider, DailyLimitError, Usage

CLEAN_RESPONSE = {"mdm": {"problems": "low", "data": "straightforward", "risk": "low"},
                  "icd10": [], "findings": [], "verdict": "pass", "confidence": 0.9}


class MockLLM(BaseProvider):
    name = "mock"

    def __init__(self, fail_on_call=None):
        super().__init__("mock-model", role="agent")
        self.calls = 0
        self.fail_on_call = fail_on_call

    def _call(self, system, user, *, json_mode, max_tokens):
        self.calls += 1
        if self.calls == self.fail_on_call:
            raise DailyLimitError("daily limit")
        return json.dumps(CLEAN_RESPONSE), Usage(1000, 80)


@pytest.fixture
def stress_ids():
    return [n["note_id"] for n, _ in load_dataset("stress")][:3]


@pytest.fixture
def mock_provider(monkeypatch):
    seen = {}
    llm = MockLLM()

    def fake_get_provider(**kwargs):
        seen.update(kwargs)
        return llm

    monkeypatch.setattr(cli, "get_provider", fake_get_provider)
    return llm, seen


def test_reviews_one_chart_as_json(mock_provider, stress_ids, capsys):
    llm, seen = mock_provider
    cli.main(["--dataset", "stress", "--id", stress_ids[0]])
    out = json.loads(capsys.readouterr().out)
    assert out["note_id"] == stress_ids[0] and out["dataset"] == "stress"
    assert out["recommended_em_level"] == "99213"  # low/straightforward/low
    assert seen == {"role": "agent", "model": None, "reasoning_effort": None}


def test_model_flag_and_show_label_and_out(mock_provider, stress_ids, capsys, tmp_path):
    llm, seen = mock_provider
    out_file = tmp_path / "reviews.jsonl"
    cli.main(["--dataset", "stress", "--id", *stress_ids[:2], "--model", "openai/gpt-oss-20b",
              "--show-label", "--out", str(out_file)])
    assert seen["model"] == "openai/gpt-oss-20b"
    printed = capsys.readouterr().out
    assert printed.count('"gold_label"') == 2
    rows = [json.loads(line) for line in out_file.read_text(encoding="utf-8").splitlines()]
    assert [r["note_id"] for r in rows] == stress_ids[:2]
    assert all("gold_label" not in r for r in rows)  # saved reviews never contain the answer


def test_unknown_id_exits_with_error(mock_provider):
    with pytest.raises(SystemExit, match="not in the stress dataset"):
        cli.main(["--dataset", "stress", "--id", "syn-9999"])


def test_daily_limit_stops_cleanly(monkeypatch, stress_ids, capsys):
    llm = MockLLM(fail_on_call=2)
    monkeypatch.setattr(cli, "get_provider", lambda **kw: llm)
    with pytest.raises(SystemExit) as info:
        cli.main(["--dataset", "stress", "--id", *stress_ids])
    assert info.value.code == 2
    assert "after 1/3 charts" in capsys.readouterr().err
    assert llm.calls == 2
