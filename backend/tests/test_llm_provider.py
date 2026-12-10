"""Provider selection and JSON parsing. No test makes a real API call."""

import os

import pytest

from margin.llm import provider as p

REAL_LOAD_DOTENV = p.load_dotenv  # captured before the autouse fixture stubs it


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.setattr(p, "load_dotenv", lambda *a, **k: None)
    for var in ("LLM_PROVIDER", "LLM_MODEL", *p.ROLE_MODEL_VARS.values(), *p.KEY_VARS.values()):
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


def test_complete_json_requests_json_mode():
    class Fake:
        name, model = "fake", "fake-1"

        def complete(self, system, user, *, json_mode=False, max_tokens=0):
            assert json_mode
            return '{"ok": true}'

    assert p.complete_json(Fake(), "sys", "user") == {"ok": True}
