"""Demo endpoints with a mocked LLM (no API calls)."""

import json

import pytest
from fastapi.testclient import TestClient

from margin import api
from margin.demo import api as demo_api
from margin.demo import data as d
from margin.evals import runner
from margin.llm.provider import DailyLimitError, LLMError
from tests.test_agent_review import MockLLM, response
from tests.test_demo_data import CLEAN_NOTE, LABEL, NOTE, review


@pytest.fixture
def demo(tmp_path, monkeypatch):
    """A saved agent-v3a run with one reviewed chart, and a mocked live LLM."""
    monkeypatch.setattr(runner, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(d, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(d, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.delenv("DEMO_RUN", raising=False)
    d.clear_caches()
    store = runner.RunStore(runner.RunConfig("stress", None, "groq", "qwen/qwen3.8-27b", "agent-v3a"))
    meta = store.start()
    store.append({"note_id": NOTE["note_id"], "status": "ok", "note_digest": runner.note_digest(NOTE),
                  "review": review(NOTE)})
    llm = MockLLM(response([], mdm=("low", "straightforward", "low"), icd10=NOTE["submitted_claim"]["icd10_codes"],
                           verdict="pass"))
    api.app.dependency_overrides[demo_api.demo_llm] = lambda: llm
    yield TestClient(api.app), llm, meta
    api.app.dependency_overrides.clear()


def test_page_and_assets_are_served(demo):
    client, _, _ = demo
    r = client.get("/")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    assert client.get("/static/index.html").status_code == 200
    for asset in ("/static/app.js", "/static/app.css"):
        assert asset in r.text and client.get(asset).status_code == 200
    assert "not for clinical or billing use" in r.text  # disclaimer shows before any script runs


def test_info_names_the_demo_run_without_its_prompt_text(demo):
    client, _, meta = demo
    body = client.get("/api/demo/info").json()
    assert body["run"]["run_key"] == meta["run_key"] and body["run"]["prompt_version"] == "agent-v3a"
    assert "system_prompt" not in body["run"] and "not for clinical or billing use" in body["disclaimer"]


def test_charts_chart_and_saved_review(demo):
    client, _, _ = demo
    assert len(client.get("/api/demo/charts").json()) == 30
    chart = client.get(f"/api/demo/charts/{NOTE['note_id']}").json()
    assert chart["claim"]["em_level"] == NOTE["submitted_claim"]["em_level"]
    assert client.get(f"/api/demo/charts/{NOTE['note_id']}/review").json()["available"] is True
    assert client.get(f"/api/demo/charts/{CLEAN_NOTE['note_id']}/review").json()["available"] is False
    assert client.get("/api/demo/charts/syn-9999").status_code == 404


def test_test_split_charts_are_not_served(demo):
    client, _, _ = demo
    test_id = d.load_dataset("stress", subset="test")[0][0]["note_id"]
    assert client.get(f"/api/demo/charts/{test_id}").status_code == 404


def test_live_review_sends_only_the_note_with_the_runs_saved_prompt(demo):
    client, llm, meta = demo
    body = client.post(f"/api/demo/charts/{NOTE['note_id']}/review/live").json()
    assert body["review"]["source"] == "live" and body["review"]["verdict_text"] == "Looks correct"
    system, user, _ = llm.prompts[0]
    assert system == meta["system_prompt"]
    assert NOTE["note_text"].strip() in user
    assert json.dumps(LABEL["issues"]) not in user and "correct_em_level" not in user
    assert body["raw"]["prompt_version"] == "agent-v3a"


@pytest.mark.parametrize("error", [DailyLimitError("tokens per day"), LLMError("groq call failed after 6 retries: Error code: 429")])
def test_rate_limits_get_a_clear_message(demo, error):
    client, llm, _ = demo
    llm.response = None

    def boom(*a, **k):
        raise error

    llm._call = boom
    r = client.post(f"/api/demo/charts/{NOTE['note_id']}/review/live")
    assert r.status_code == 429 and "Rate limit reached" in r.json()["detail"]


def test_other_model_failures_are_502(demo):
    client, llm, _ = demo
    llm._call = lambda *a, **k: (_ for _ in ()).throw(LLMError("groq call failed (400): bad"))
    assert client.post(f"/api/demo/charts/{NOTE['note_id']}/review/live").status_code == 502


def test_answer_key_scores_the_saved_or_a_sent_review(demo):
    client, _, _ = demo
    saved = client.post(f"/api/demo/charts/{NOTE['note_id']}/answer-key", json={}).json()
    assert saved["gold_em_level"] == LABEL["correct_em_level"] and saved["scoring"]["verdict_correct"] is False
    live = client.post(f"/api/demo/charts/{NOTE['note_id']}/review/live").json()["raw"]
    scored = client.post(f"/api/demo/charts/{NOTE['note_id']}/answer-key", json={"review": live}).json()
    assert "scoring" in scored and scored["issues"][0]["type"] == LABEL["issues"][0]["type"]


def test_evals_endpoint_works_with_no_reports(demo):
    client, _, _ = demo
    assert client.get("/api/demo/evals").json()["columns"] == []
