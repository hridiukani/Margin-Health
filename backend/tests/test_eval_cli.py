"""End-to-end eval CLI with a mocked agent and provider (no LLM calls)."""

import json

import pytest

from margin.evals import __main__ as cli
from margin.evals import runner
from margin.llm.provider import DailyLimitError
from tests.test_eval_runner import fake_review


class FakeLLM:
    name, model = "groq", "qwen/qwen3.8-27b"

    def __init__(self, call_log):
        self.call_log = call_log


@pytest.fixture
def env(tmp_path, monkeypatch):
    call_log = tmp_path / "llm_calls.jsonl"
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(cli, "get_provider", lambda **kw: FakeLLM(call_log))
    state = {"calls": 0, "daily_limit_after": None}

    def agent(llm, note, *, dataset=None, tag=None, prompt_version=None, system_prompt=None):
        state.setdefault("system_prompts", []).append(system_prompt)
        if state["daily_limit_after"] is not None and state["calls"] >= state["daily_limit_after"]:
            raise DailyLimitError("tokens per day")
        state["calls"] += 1
        with call_log.open("a", encoding="utf-8") as f:  # what the real provider would log
            f.write(json.dumps({"tag": tag, "model": llm.model, "input_tokens": 1000, "output_tokens": 250, "latency_s": 2.0}) + "\n")
        return fake_review(note, verdict="flag" if note["submitted_claim"]["em_level"] == "99215" else "pass")

    monkeypatch.setattr(runner, "review_note", agent)
    return tmp_path, state


def run(tmp_path, *extra):
    cli.main(["--dataset", "stress", "--limit", "3", "--out-dir", str(tmp_path / "reports"), *extra])


def test_cli_runs_scores_and_writes_reports(env, capsys):
    tmp_path, state = env
    run(tmp_path)
    out = capsys.readouterr().out
    assert state["calls"] == 3
    assert "Chart flag precision" in out and "Tokens per chart" in out and "1,250" in out
    reports = sorted(p.suffix for p in (tmp_path / "reports").iterdir())
    assert reports == [".json", ".md"]
    data = json.loads(next((tmp_path / "reports").glob("*.json")).read_text(encoding="utf-8"))
    assert data["run"]["prompt_version"] == "agent-v2" and data["run"]["dataset"] == "stress"
    assert data["charts"]["scored"] == 3 and data["metrics"]["usage"]["charts_with_usage"] == 3


def test_cli_daily_limit_exits_2_and_resumes(env, capsys):
    tmp_path, state = env
    state["daily_limit_after"] = 1
    with pytest.raises(SystemExit) as e:
        run(tmp_path)
    assert e.value.code == 2
    captured = capsys.readouterr()
    assert "PARTIAL RUN" in captured.out and "1/3 charts done, 2 remaining" in captured.err

    state["daily_limit_after"] = None
    run(tmp_path)
    assert state["calls"] == 3  # 1 before the stop + 2 resumed, none repeated
    assert "PARTIAL RUN" not in capsys.readouterr().out


def test_report_only_makes_no_calls(env, monkeypatch, capsys):
    tmp_path, state = env
    run(tmp_path)
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("AGENT_MODEL", "qwen/qwen3.8-27b")
    monkeypatch.setenv("LLM_CALL_LOG", str(tmp_path / "llm_calls.jsonl"))
    monkeypatch.setattr(cli, "get_provider", lambda **kw: pytest.fail("report-only must not build a provider"))
    run(tmp_path, "--report-only")
    assert state["calls"] == 3
    assert "Charts scored: 3 of 3" in capsys.readouterr().out


def test_eval_subset_requires_aci():
    with pytest.raises(SystemExit, match="aci only"):
        cli.main(["--dataset", "stress", "--eval-subset"])


def test_split_filters_charts_but_shares_the_run(env):
    tmp_path, state = env
    cli.main(["--dataset", "stress", "--split", "dev", "--limit", "2", "--out-dir", str(tmp_path / "reports")])
    from margin.data.stress.split import load_split

    runs = list((tmp_path / "runs").glob("*.jsonl"))
    from margin.agent.prompt import prompt_fingerprint

    # same key as the full stress run
    assert [p.name for p in runs] == [f"stress-all-qwen-qwen3.8-27b-agent-v2-{prompt_fingerprint('agent-v2')}.jsonl"]
    saved = [json.loads(line)["note_id"] for line in runs[0].read_text(encoding="utf-8").splitlines()]
    assert saved == load_split("dev")[:2]
    report = next((tmp_path / "reports").glob("*_dev.json"))
    assert json.loads(report.read_text(encoding="utf-8"))["run"]["split"] == "dev"


def test_split_requires_stress():
    with pytest.raises(SystemExit, match="stress only"):
        cli.main(["--dataset", "aci", "--split", "dev"])


def test_report_only_can_open_an_older_run_by_key(env, monkeypatch, capsys):
    tmp_path, state = env
    run(tmp_path)  # makes a run under the current agent-v2 text
    key = next((tmp_path / "runs").glob("*.meta.json")).name.removesuffix(".meta.json")
    from margin.agent import prompt

    monkeypatch.setitem(prompt.PROMPTS, "agent-v2", prompt.PROMPTS["agent-v2"] + " reworded")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setattr(cli, "get_provider", lambda **kw: pytest.fail("report-only must not build a provider"))
    with pytest.raises(SystemExit, match="no saved run"):  # current wording has no run, and none is created
        run(tmp_path, "--report-only")
    assert len(list((tmp_path / "runs").glob("*.meta.json"))) == 1
    capsys.readouterr()
    run(tmp_path, "--report-only", "--run", key)
    assert "Charts scored: 3 of 3" in capsys.readouterr().out and state["calls"] == 3


def test_run_resumes_a_saved_run_with_its_own_wording_and_model(env, monkeypatch):
    tmp_path, state = env
    run(tmp_path)  # 3 charts under the current agent-v2 text
    key = next((tmp_path / "runs").glob("*.meta.json")).name.removesuffix(".meta.json")
    original = state["system_prompts"][0]
    from margin.agent import prompt

    monkeypatch.setitem(prompt.PROMPTS, "agent-v2", original + " reworded")
    models = []
    monkeypatch.setattr(cli, "get_provider", lambda **kw: models.append(kw["model"]) or FakeLLM(tmp_path / "llm_calls.jsonl"))
    cli.main(["--dataset", "stress", "--limit", "4", "--run", key, "--model", "some-other-model",
              "--out-dir", str(tmp_path / "reports")])
    assert state["calls"] == 4 and state["system_prompts"][-1] == original  # only chart 4, with the saved text
    assert models == ["qwen/qwen3.8-27b"]  # the run's model, not --model


def test_run_cannot_be_combined_with_fresh(env):
    with pytest.raises(SystemExit, match="can't be combined"):
        run(env[0], "--run", "x", "--fresh")
