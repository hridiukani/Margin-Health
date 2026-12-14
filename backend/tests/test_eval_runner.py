"""Eval runner with a mocked agent (no LLM)."""

import json

import pytest

from margin.agent.schema import AgentReview
from margin.data.datasets import load_dataset
from margin.evals import runner
from margin.llm.provider import DailyLimitError, LLMError

CONFIG = runner.RunConfig(dataset="stress", subset=None, provider="mock", model="qwen/qwen3.8-27b")


def fake_review(note, verdict="pass"):
    return AgentReview.model_validate({
        "note_id": note["note_id"], "dataset": "stress", "verdict": verdict, "model_verdict": verdict,
        "recommended_em_level": note["submitted_claim"]["em_level"], "recommended_icd10": note["submitted_claim"]["icd10_codes"],
        "mdm": {"problems": "low", "data": "low", "risk": "low"}, "findings": [], "confidence": 0.9,
        "ungrounded_findings": 0, "submitted_claim": note["submitted_claim"], "provider": "mock",
        "model": "qwen/qwen3.8-27b", "prompt_version": "agent-v2", "usage": {"total_tokens": 1200},
    })


class MockAgent:
    """Stands in for review_note; records exactly what the agent would see."""

    def __init__(self, fail_ids=(), daily_limit_after=None):
        self.seen = []
        self.fail_ids = set(fail_ids)
        self.daily_limit_after = daily_limit_after

    def __call__(self, llm, note, *, dataset=None, tag=None, prompt_version=None, system_prompt=None):
        self.prompt_versions = getattr(self, "prompt_versions", []) + [prompt_version]
        self.system_prompts = getattr(self, "system_prompts", []) + [system_prompt]
        if self.daily_limit_after is not None and len(self.seen) >= self.daily_limit_after:
            raise DailyLimitError("daily limit")
        self.seen.append((note, tag))
        if note["note_id"] in self.fail_ids:
            raise LLMError("bad output")
        return fake_review(note)


@pytest.fixture
def store(tmp_path):
    s = runner.RunStore(CONFIG, runs_dir=tmp_path)
    return s, s.start()


def test_run_key_includes_dataset_subset_model_prompt_and_its_hash(monkeypatch):
    from margin.agent import prompt

    fp = prompt.prompt_fingerprint("agent-v2")
    assert CONFIG.run_key == f"stress-all-qwen-qwen3.8-27b-agent-v2-{fp}"
    monkeypatch.setitem(prompt.PROMPTS, "agent-v2", prompt.PROMPTS["agent-v2"] + " edited")
    assert CONFIG.run_key != f"stress-all-qwen-qwen3.8-27b-agent-v2-{fp}"  # any wording change is a new run


def test_runner_passes_the_configured_prompt_version(tmp_path, monkeypatch):
    from margin.agent import prompt

    monkeypatch.setitem(prompt.PROMPTS, "agent-test", "x")
    s = runner.RunStore(runner.RunConfig("stress", None, "mock", "m", prompt_version="agent-test"), runs_dir=tmp_path)
    agent = MockAgent()
    runner.run_eval(None, load_dataset("stress")[:2], s, s.start()["run_uid"], review_fn=agent, log=lambda *_: None)
    assert agent.prompt_versions == ["agent-test", "agent-test"]
    assert s.path.name.startswith("stress-all-m-agent-test-")


def test_select_charts_and_limit():
    pairs, info = runner.select_charts("stress", limit=5)
    assert len(pairs) == 5 and info == {"in_dataset": 60, "selected": 5}


def test_aci_keeps_only_verified_charts(monkeypatch):
    rows = [({"note_id": f"D2N00{i}"}, {"reference": {"verified": i % 2 == 0}}) for i in range(1, 7)]
    monkeypatch.setattr(runner, "load_dataset", lambda name, subset=None: rows)
    pairs, info = runner.select_charts("aci", subset="eval")
    assert [n["note_id"] for n, _ in pairs] == ["D2N002", "D2N004", "D2N006"]
    assert info == {"in_dataset": 6, "verified": 3, "selected": 3}


def test_agent_never_sees_gold_labels(store):
    s, meta = store
    pairs = load_dataset("stress")[:4]
    agent = MockAgent()
    runner.run_eval(None, pairs, s, meta["run_uid"], review_fn=agent, log=lambda *_: None)
    for (note, tag), (orig_note, label) in zip(agent.seen, pairs):
        assert note is orig_note
        sent = json.dumps(note)
        assert "correct_em_level" not in sent and "supported_icd10" not in sent and '"issues"' not in sent
        assert tag == f"eval:{meta['run_uid']}:{orig_note['note_id']}"


def test_results_are_saved_per_chart_and_resume_after_daily_limit(store):
    s, meta = store
    pairs = load_dataset("stress")[:5]
    status = runner.run_eval(None, pairs, s, meta["run_uid"], review_fn=MockAgent(daily_limit_after=2), log=lambda *_: None)
    assert status == {"reviewed": 2, "failed": 0, "skipped": 0, "stopped": "daily_limit"}
    assert len(s.load()) == 2

    # Next day: same run key and run_uid, resumes at chart 3.
    again = runner.RunStore(CONFIG, runs_dir=s.path.parent)
    assert again.start()["run_uid"] == meta["run_uid"]
    agent = MockAgent()
    status = runner.run_eval(None, pairs, again, meta["run_uid"], review_fn=agent, log=lambda *_: None)
    assert status["skipped"] == 2 and status["reviewed"] == 3
    assert [n["note_id"] for n, _ in agent.seen] == [n["note_id"] for n, _ in pairs[2:]]


def test_failed_charts_are_recorded_and_retried(store):
    s, meta = store
    pairs = load_dataset("stress")[:3]
    bad = pairs[1][0]["note_id"]
    runner.run_eval(None, pairs, s, meta["run_uid"], review_fn=MockAgent(fail_ids={bad}), log=lambda *_: None)
    assert s.load()[bad]["status"] == "failed"
    agent = MockAgent()
    runner.run_eval(None, pairs, s, meta["run_uid"], review_fn=agent, log=lambda *_: None)
    assert [n["note_id"] for n, _ in agent.seen] == [bad]
    assert s.load()[bad]["status"] == "ok"


def test_fresh_archives_previous_results(store):
    s, meta = store
    s.append({"note_id": "x", "status": "ok"})
    new_meta = runner.RunStore(CONFIG, runs_dir=s.path.parent).start(fresh=True)
    assert new_meta["run_uid"] != meta["run_uid"]
    assert s.load() == {}
    assert list(s.path.parent.glob("*.archived-*"))


def test_usage_is_read_from_call_log_for_this_run_only(tmp_path):
    log = tmp_path / "calls.jsonl"
    rows = [
        {"tag": "eval:abc:syn-0001", "model": "m", "input_tokens": 1000, "output_tokens": 200, "latency_s": 1.0},
        {"tag": "eval:abc:syn-0001", "model": "m", "input_tokens": 1000, "output_tokens": 100, "latency_s": 0.5},  # retry
        {"tag": "eval:abc:syn-0002", "model": "m", "input_tokens": 900, "output_tokens": 150, "latency_s": 2.0},
        {"tag": "eval:other:syn-0001", "model": "m", "input_tokens": 5, "output_tokens": 5, "latency_s": 9.0},
        {"tag": "D2N001", "model": "m", "input_tokens": 5, "output_tokens": 5, "latency_s": 9.0},
    ]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    usage = runner.usage_from_call_log("abc", log)
    assert usage["syn-0001"] == {"model": "m", "input_tokens": 2000, "output_tokens": 300, "latency_s": 1.5, "calls": 2}
    assert set(usage) == {"syn-0001", "syn-0002"}


def test_changed_note_or_claim_is_reviewed_again(store):
    s, meta = store
    pairs = load_dataset("stress")[:2]
    runner.run_eval(None, pairs, s, meta["run_uid"], review_fn=MockAgent(), log=lambda *_: None)
    assert all("note_digest" in r for r in s.load().values())
    note, label = pairs[0]
    changed = [({**note, "submitted_claim": {**note["submitted_claim"], "em_level": "99215"}}, label), pairs[1]]
    agent = MockAgent()
    status = runner.run_eval(None, changed, s, meta["run_uid"], review_fn=agent, log=lambda *_: None)
    assert [n["note_id"] for n, _ in agent.seen] == [note["note_id"]] and status["skipped"] == 1


def test_records_without_digest_fall_back_to_the_saved_claim():
    note = load_dataset("stress")[0][0]
    old = {"status": "ok", "review": {"submitted_claim": note["submitted_claim"]}}
    assert runner.is_current(old, note)
    assert not runner.is_current(old, {**note, "submitted_claim": {"em_level": "99215", "icd10_codes": []}})
    assert not runner.is_current({"status": "failed"}, note) and not runner.is_current(None, note)


def test_new_run_saves_its_exact_prompt_text(store):
    from margin.agent import prompt

    s, meta = store
    assert meta["system_prompt"] == prompt.PROMPTS["agent-v2"]
    assert meta["prompt_fingerprint"] == prompt.text_fingerprint(meta["system_prompt"])
    assert json.loads(s.meta_path.read_text(encoding="utf-8"))["system_prompt"] == meta["system_prompt"]


def test_resume_uses_the_saved_text_even_if_the_registry_changed(store, monkeypatch):
    from margin.agent import prompt

    s, meta = store
    original = meta["system_prompt"]
    monkeypatch.setitem(prompt.PROMPTS, "agent-v2", original + " (edited later)")
    reopened = runner.RunStore.open_existing(s.path.stem, runs_dir=s.path.parent)
    assert reopened.config.prompt_text == original and reopened.config.run_key == s.path.stem
    agent = MockAgent()
    runner.run_eval(None, load_dataset("stress")[:1], reopened, meta["run_uid"], review_fn=agent, log=lambda *_: None)
    assert agent.system_prompts == [original]


def test_old_metadata_is_backfilled_only_when_the_registry_text_matches(tmp_path, monkeypatch):
    from margin.agent import prompt

    s = runner.RunStore(CONFIG, runs_dir=tmp_path)
    meta = s.start()
    del meta["system_prompt"]
    s.meta_path.write_text(json.dumps(meta), encoding="utf-8")
    assert s.start()["system_prompt"] == prompt.PROMPTS["agent-v2"]  # registry still matches the fingerprint
    assert "system_prompt" in json.loads(s.meta_path.read_text(encoding="utf-8"))

    s.meta_path.write_text(json.dumps(meta), encoding="utf-8")
    monkeypatch.setitem(prompt.PROMPTS, "agent-v2", "different text")
    with pytest.raises(ValueError, match="no saved prompt text"):
        s.start()


def test_tampered_saved_text_is_rejected(store):
    s, meta = store
    s.meta_path.write_text(json.dumps({**meta, "system_prompt": meta["system_prompt"] + "x"}), encoding="utf-8")
    with pytest.raises(ValueError, match="does not match its fingerprint"):
        s.start()
