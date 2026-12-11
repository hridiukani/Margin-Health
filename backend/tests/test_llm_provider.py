"""Provider selection and JSON parsing. No test makes a real API call."""

import json
import os

import pytest

from margin.llm import provider as p

REAL_LOAD_DOTENV = p.load_dotenv  # captured before the autouse fixture stubs it


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.setattr(p, "load_dotenv", lambda *a, **k: None)
    for var in ("LLM_PROVIDER", "LLM_MODEL", "LLM_REASONING_EFFORT", "LLM_CALL_LOG", "LLM_TPM_LIMIT", "LLM_RPM_LIMIT",
                *p.ROLE_MODEL_VARS.values(), *p.ROLE_EFFORT_VARS.values(), *p.KEY_VARS.values()):
        monkeypatch.delenv(var, raising=False)


def test_unknown_provider_is_rejected(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "mystery")
    with pytest.raises(p.LLMError, match="LLM_PROVIDER"):
        p.get_provider()


def test_missing_key_is_reported(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    with pytest.raises(p.LLMError, match="ANTHROPIC_API_KEY"):
        p.get_provider()


@pytest.mark.parametrize("name", ["groq", "openai", "anthropic"])
def test_env_var_selects_provider_and_default_model(monkeypatch, name):
    monkeypatch.setenv("LLM_PROVIDER", name)
    monkeypatch.setenv(p.KEY_VARS[name], "test-key")
    llm = p.get_provider()
    assert llm.name == name
    assert llm.model == p.DEFAULT_MODELS[name]


def test_llm_model_overrides_default(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "some-other-model")
    assert p.get_provider().model == "some-other-model"


@pytest.mark.parametrize(
    "env, role, flag, expected",
    [
        ({}, "draft", None, p.DEFAULT_MODELS["groq"]),
        ({}, "agent", None, "qwen/qwen3.8-27b"),  # agent's groq default
        ({"AGENT_MODEL": "openai/gpt-oss-20b"}, "agent", None, "openai/gpt-oss-20b"),
        ({"AGENT_MODEL": "openai/gpt-oss-20b"}, "agent", "from-flag", "from-flag"),
        ({"LLM_MODEL": "shared"}, "draft", None, "shared"),
        ({"LLM_MODEL": "shared", "DRAFT_MODEL": "drafter"}, "draft", None, "drafter"),
        ({"LLM_MODEL": "shared", "DRAFT_MODEL": "drafter"}, "agent", None, "shared"),
        ({"LLM_MODEL": "shared", "AGENT_MODEL": "agent-m"}, "agent", None, "agent-m"),
        ({"DRAFT_MODEL": "drafter"}, "draft", "from-flag", "from-flag"),
        ({"DRAFT_MODEL": "  "}, "draft", None, p.DEFAULT_MODELS["groq"]),  # blank means unset
    ],
)
def test_role_models_fall_back_to_llm_model(monkeypatch, env, role, flag, expected):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert p.get_provider(role=role, model=flag).model == expected


def test_unknown_role_is_rejected():
    with pytest.raises(p.LLMError, match="role"):
        p.resolve_model("groq", role="writer")


@pytest.mark.parametrize(
    "env, role, flag, expected",
    [
        ({}, "draft", None, "low"),  # drafting defaults to low
        ({}, "agent", None, None),
        ({"LLM_REASONING_EFFORT": "medium"}, "agent", None, "medium"),
        ({"LLM_REASONING_EFFORT": "medium", "DRAFT_REASONING_EFFORT": "high"}, "draft", None, "high"),
        ({"DRAFT_REASONING_EFFORT": "high"}, "draft", "low", "low"),
    ],
)
def test_reasoning_effort_resolution(monkeypatch, env, role, flag, expected):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    assert p.resolve_reasoning_effort(role, flag) == expected


def test_invalid_reasoning_effort_is_rejected():
    with pytest.raises(p.LLMError, match="reasoning effort"):
        p.resolve_reasoning_effort("draft", "extreme")


def _capturing_client(captured):
    class Resp:
        choices = [type("C", (), {"message": type("M", (), {"content": "{}"})()})()]
        usage = None

    class Client:
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    captured.update(kwargs)
                    return Resp()

    return Client()


@pytest.mark.parametrize("model, sent", [("openai/gpt-oss-120b", "low"), ("qwen/qwen3.8-27b", None)])
def test_reasoning_effort_only_sent_to_gpt_oss(model, sent):
    captured: dict = {}
    llm = p.OpenAICompatibleProvider("groq", model, "key", client=_capturing_client(captured), reasoning_effort="low")
    result = llm.complete("s", "u")
    assert captured.get("reasoning_effort") == sent
    assert result.reasoning_effort == sent


def test_groq_gets_free_plan_limits_with_headroom():
    rl = p.build_limiter("groq")
    assert (rl.tpm, rl.rpm) == (7200, 27)


def test_limits_can_be_overridden_or_disabled(monkeypatch):
    assert p.build_limiter("anthropic") is None
    monkeypatch.setenv("LLM_TPM_LIMIT", "20000")
    monkeypatch.setenv("LLM_RPM_LIMIT", "off")
    rl = p.build_limiter("groq")
    assert (rl.tpm, rl.rpm) == (18000, None)


def test_calls_are_throttled_and_settled_to_actual_usage():
    from margin.llm.ratelimit import RateLimiter

    now = [0.0]
    sleeps = []

    def sleep(s):
        sleeps.append(s)
        now[0] += s

    limiter = RateLimiter(3000, None, clock=lambda: now[0], sleep=sleep)
    llm = EchoProvider("fake-1", limiter=limiter)  # each call really uses 150 tokens
    for _ in range(10):
        result = llm.complete("s" * 3500, "u", json_mode=True)  # ~1000 input + output estimate
    # After the first call the output estimate tracks real output (30 tokens), so most calls fit.
    assert limiter.tokens_in_window() == 1500
    assert result.usage_record()["throttled_s"] >= 0
    assert llm.estimate_call_tokens("s" * 3500, "u", 4096) < 1100


def test_dotenv_does_not_override_existing_env(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("# comment\nLLM_PROVIDER=openai\nLLM_MODEL=\nOPENAI_API_KEY='from-file'\n", encoding="utf-8")
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    # Register OPENAI_API_KEY with monkeypatch so whatever load_dotenv sets is undone afterwards.
    monkeypatch.setenv("OPENAI_API_KEY", "placeholder")
    monkeypatch.delenv("OPENAI_API_KEY")

    REAL_LOAD_DOTENV(env)

    assert os.environ["LLM_PROVIDER"] == "groq"
    assert os.environ["OPENAI_API_KEY"] == "from-file"
    assert "LLM_MODEL" not in os.environ


def test_dotenv_strips_inline_comments_but_not_quoted_hashes(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text(
        "DRAFT_MODEL=          # ACI drafting\n"
        "AGENT_MODEL=openai/gpt-oss-20b  # agent\n"
        "LLM_CALL_LOG='logs/#1.jsonl'\n",
        encoding="utf-8",
    )
    for var in ("DRAFT_MODEL", "AGENT_MODEL", "LLM_CALL_LOG"):
        monkeypatch.setenv(var, "placeholder")
        monkeypatch.delenv(var)

    REAL_LOAD_DOTENV(env)

    assert "DRAFT_MODEL" not in os.environ  # comment only: stays unset
    assert os.environ["AGENT_MODEL"] == "openai/gpt-oss-20b"
    assert os.environ["LLM_CALL_LOG"] == "logs/#1.jsonl"


def test_env_example_parses_to_no_values_except_defaults(tmp_path, monkeypatch):
    """Copying .env.example must not set any model to comment text."""
    from pathlib import Path

    example = Path(p.REPO_ROOT / ".env.example")
    keys = [line.split("=", 1)[0] for line in example.read_text(encoding="utf-8").splitlines() if "=" in line and not line.startswith("#")]
    for k in keys:
        monkeypatch.setenv(k, "placeholder")
        monkeypatch.delenv(k)
    REAL_LOAD_DOTENV(example)
    set_keys = {k for k in keys if k in os.environ}
    assert set_keys == {"LLM_PROVIDER", "NEXT_PUBLIC_API_URL"}


@pytest.mark.parametrize(
    "text",
    [
        '{"a": 1}',
        '```json\n{"a": 1}\n```',
        'Here is the coding:\n{"a": 1}\nThanks.',
    ],
)
def test_parse_json_tolerates_wrapping(text):
    assert p.parse_json(text) == {"a": 1}


@pytest.mark.parametrize("text", ["no json here", "[1, 2]", "{broken"])
def test_parse_json_rejects_non_objects(text):
    with pytest.raises(p.LLMError):
        p.parse_json(text)


class EchoProvider(p.BaseProvider):
    name = "fake"

    def _call(self, system, user, *, json_mode, max_tokens):
        assert json_mode
        return '{"ok": true}', p.Usage(input_tokens=120, output_tokens=30, reasoning_tokens=10)


def test_complete_json_requests_json_mode_and_returns_usage():
    data, result = p.complete_json(EchoProvider("fake-1"), "sys", "user")
    assert data == {"ok": True}
    assert result.usage.total_tokens == 150
    assert result.usage_record()["reasoning_tokens"] == 10


def test_each_call_is_appended_to_the_call_log(tmp_path):
    log = tmp_path / "calls.jsonl"
    llm = EchoProvider("fake-1", role="draft", call_log=log)
    p.complete_json(llm, "sys", "user", tag="D2N001")
    p.complete_json(llm, "sys", "user", tag="D2N002")
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [r["tag"] for r in rows] == ["D2N001", "D2N002"]
    assert rows[0]["role"] == "draft" and rows[0]["total_tokens"] == 150 and rows[0]["model"] == "fake-1"


def test_openai_usage_is_parsed_from_a_mocked_client():
    class Resp:
        choices = [type("C", (), {"message": type("M", (), {"content": '{"a": 1}'})()})()]
        usage = type("U", (), {"prompt_tokens": 800, "completion_tokens": 250,
                               "completion_tokens_details": type("D", (), {"reasoning_tokens": 90})()})()

    class Client:
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    return Resp()

    llm = p.OpenAICompatibleProvider("groq", "m", "key", client=Client())
    result = llm.complete("s", "u")
    assert result.usage == p.Usage(800, 250, 90)
