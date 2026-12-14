"""Retry and daily-limit handling, with a mocked client raising real SDK exceptions.

Tests may import vendor SDKs (and their HTTP client) to build realistic errors; app code still goes
through margin.llm.provider only.
"""

import anthropic
import httpx2 as httpx  # the HTTP client the current openai/anthropic SDKs use
import openai
import pytest

from margin.llm import provider as p
from margin.llm.retry import RetryPolicy, classify, parse_duration

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TPM_MSG = ("Rate limit reached for model `openai/gpt-oss-120b` in organization `org_x` service tier `on_demand` "
           "on tokens per minute (TPM): Limit 8000, Used 7400, Requested 1800. Please try again in 9.15s.")
TPD_MSG = ("Rate limit reached for model `openai/gpt-oss-120b` in organization `org_x` service tier `on_demand` "
           "on tokens per day (TPD): Limit 200000, Used 199100, Requested 1800. Please try again in 7m12.5s.")


def _response(status, headers=None):
    return httpx.Response(status, headers=headers or {}, request=httpx.Request("POST", GROQ_URL))


def rate_limit(message=TPM_MSG, headers=None):
    return openai.RateLimitError(message, response=_response(429, headers), body=None)


def server_error():
    return openai.InternalServerError("Service Unavailable", response=_response(503), body=None)


def connection_error():
    return openai.APIConnectionError(request=httpx.Request("POST", GROQ_URL))


class Resp:
    def __init__(self, text='{"ok": true}'):
        self.choices = [type("C", (), {"message": type("M", (), {"content": text})()})()]
        self.usage = type("U", (), {"prompt_tokens": 500, "completion_tokens": 100, "completion_tokens_details": None})()


class MockClient:
    """Mimics client.chat.completions.create; plays a script of exceptions and responses."""

    def __init__(self, script):
        self.script = list(script)
        self.calls = 0
        outer = self

        class Completions:
            @staticmethod
            def create(**kwargs):
                outer.calls += 1
                item = outer.script.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item

        self.chat = type("Chat", (), {"completions": Completions})()


@pytest.fixture
def make_llm():
    def make(script, **kwargs):
        sleeps: list[float] = []
        client = MockClient(script)
        llm = p.OpenAICompatibleProvider("groq", "openai/gpt-oss-120b", "key", client=client, sleep=sleeps.append, **kwargs)
        return llm, client, sleeps

    return make


# --- parsing and classification ----------------------------------------------


@pytest.mark.parametrize(
    "value, seconds",
    [("3", 3.0), ("2.5", 2.5), ("7.66s", 7.66), ("2m59.5s", 179.5), ("1h2m", 3720.0), ("250ms", 0.25), ("soon", None), (None, None)],
)
def test_parse_duration(value, seconds):
    assert parse_duration(value) == (pytest.approx(seconds) if seconds is not None else None)


def test_retry_after_header_wins():
    d = classify(rate_limit(headers={"retry-after": "4"}))
    assert d.retryable and not d.daily_limit and d.retry_after_s == 4.0


def test_message_hint_used_when_header_missing():
    assert classify(rate_limit()).retry_after_s == pytest.approx(9.15)


def test_daily_limit_detected_from_message():
    d = classify(rate_limit(TPD_MSG, headers={"retry-after": "433"}))
    assert d.daily_limit


def test_long_retry_after_is_treated_as_daily():
    d = classify(rate_limit("Rate limit reached.", headers={"retry-after": "3600"}))
    assert d.daily_limit


def test_non_retryable_errors():
    bad_request = openai.BadRequestError("bad", response=_response(400), body=None)
    assert not classify(bad_request).retryable
    assert not classify(ValueError("boom")).retryable


def test_anthropic_errors_classify_the_same_way():
    resp = httpx.Response(429, headers={"retry-after": "2"}, request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))
    d = classify(anthropic.RateLimitError("rate limited", response=resp, body=None))
    assert d.retryable and d.retry_after_s == 2.0


# --- retry loop with the mocked client -------------------------------------


def test_429_waits_for_retry_after_then_succeeds(make_llm):
    llm, client, sleeps = make_llm([rate_limit(headers={"retry-after": "3"}), Resp()])
    result = llm.complete("s", "u")
    assert result.text == '{"ok": true}'
    assert client.calls == 2
    assert sleeps == [3.5]  # retry-after plus a small margin
    assert result.retries == 1 and result.backoff_s == 3.5


def test_transient_errors_back_off_exponentially(make_llm):
    llm, client, sleeps = make_llm([server_error(), connection_error(), server_error(), Resp()])
    result = llm.complete("s", "u")
    assert sleeps == [2.0, 4.0, 8.0]
    assert result.retries == 3


def test_backoff_is_capped(make_llm):
    llm, _, sleeps = make_llm([server_error()] * 4 + [Resp()], retry=RetryPolicy(max_retries=5, base_delay_s=10, max_delay_s=25))
    llm.complete("s", "u")
    assert sleeps == [10, 20, 25, 25]


def test_gives_up_after_max_retries(make_llm):
    llm, client, sleeps = make_llm([rate_limit()] * 3, retry=RetryPolicy(max_retries=2))
    with pytest.raises(p.LLMError, match="after 2 retries"):
        llm.complete("s", "u")
    assert client.calls == 3 and len(sleeps) == 2


def test_daily_limit_stops_immediately_without_retrying(make_llm):
    llm, client, sleeps = make_llm([rate_limit(TPD_MSG, headers={"retry-after": "433"}), Resp()])
    with pytest.raises(p.DailyLimitError) as info:
        llm.complete("s", "u")
    assert client.calls == 1 and sleeps == []
    assert info.value.retry_after_s == 433.0


def test_non_retryable_error_is_wrapped_without_retrying(make_llm):
    # e.g. Groq's 400 "Failed to generate JSON" when the model emits invalid JSON in JSON mode
    err = openai.BadRequestError("Failed to generate JSON", response=_response(400), body=None)
    llm, client, sleeps = make_llm([err])
    with pytest.raises(p.LLMError, match="400.*Failed to generate JSON") as info:
        llm.complete("s", "u")
    assert info.value.__cause__ is err
    assert client.calls == 1 and sleeps == []


def test_default_clients_disable_sdk_retries(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "k")
    llm = p.get_provider("groq")
    assert llm._client.max_retries == 0
