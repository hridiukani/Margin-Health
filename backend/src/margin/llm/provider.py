"""The single entry point for LLM calls. No other module imports a vendor SDK.

Pick a provider with LLM_PROVIDER (groq | openai | anthropic). Models are set
per role, so drafting and the review agent can use different models from the
same provider:

    role "draft" (ACI reference drafting): --model, else DRAFT_MODEL, else LLM_MODEL
    role "agent" (review agent and evals): --model, else AGENT_MODEL, else LLM_MODEL

then the role's default for the provider (agent on groq: qwen/qwen3.8-27b),
and finally the provider's default model.

Reasoning effort (low | medium | high) is resolved the same way, from
--reasoning-effort, DRAFT_REASONING_EFFORT / AGENT_REASONING_EFFORT, then
LLM_REASONING_EFFORT. Drafting defaults to low. It is only sent to models that
support it (gpt-oss); for other models it is ignored. Keys come from GROQ_API_KEY, OPENAI_API_KEY, or
ANTHROPIC_API_KEY. A .env file at the repo root is read if present; real
environment variables take precedence.

    llm = get_provider(role="draft")
    result = llm.complete(system="...", user="...")      # Completion: .text, .usage
    data, result = complete_json(llm, system="...", user="...")

Calls are throttled client-side to stay under tokens/requests-per-minute
limits (LLM_TPM_LIMIT, LLM_RPM_LIMIT; Groq defaults to its free plan, 8000
tokens and 30 requests per minute, with 10% headroom). Set either to "off" to
disable.

Rate-limit (429) errors are retried after the server's retry-after, with
exponential backoff for transient errors. A daily limit raises DailyLimitError
so long runs can stop cleanly and resume later.

Every call's token usage is returned on the Completion and appended to a
call log (results/llm_calls.jsonl by default, override with LLM_CALL_LOG), so
evals can report tokens and cost per chart.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from margin.llm.ratelimit import RateLimiter, estimate_tokens
from margin.llm.retry import RetryPolicy, classify

REPO_ROOT = Path(__file__).resolve().parents[4]

DEFAULT_MODELS: dict[str, str] = {
    "groq": "openai/gpt-oss-120b",
    "openai": "gpt-4.1",
    "anthropic": "claude-sonnet-5-5",
}
KEY_VARS: dict[str, str] = {
    "groq": "GROQ_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}
ROLE_MODEL_VARS: dict[str, str] = {
    "draft": "DRAFT_MODEL",
    "agent": "AGENT_MODEL",
}
# Role-specific defaults, used when neither the role's env var nor LLM_MODEL is set.
ROLE_DEFAULT_MODELS: dict[str, dict[str, str]] = {
    "agent": {"groq": "qwen/qwen3.8-27b"},
}
ROLE_EFFORT_VARS: dict[str, str] = {
    "draft": "DRAFT_REASONING_EFFORT",
    "agent": "AGENT_REASONING_EFFORT",
}
ROLE_DEFAULT_EFFORT: dict[str, str] = {"draft": "low"}
REASONING_EFFORTS = ("low", "medium", "high")
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MAX_TOKENS = 4096
DEFAULT_CALL_LOG = REPO_ROOT / "results" / "llm_calls.jsonl"
# Per-model (tokens per minute, requests per minute). Groq's free plan.
DEFAULT_RATE_LIMITS: dict[str, tuple[int, int]] = {"groq": (8000, 30)}
RATE_LIMIT_HEADROOM = 0.9


class LLMError(RuntimeError):
    pass


class DailyLimitError(LLMError):
    """The provider's daily quota is used up; retrying today will not help."""

    def __init__(self, message: str, retry_after_s: float | None = None):
        super().__init__(message)
        self.retry_after_s = retry_after_s


@dataclass(frozen=True)
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0  # includes reasoning tokens where the API counts them as output
    reasoning_tokens: int | None = None

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass(frozen=True)
class Completion:
    text: str
    provider: str
    model: str
    usage: Usage = field(default_factory=Usage)
    latency_s: float = 0.0
    reasoning_effort: str | None = None  # effort actually sent, None if not applicable
    throttled_s: float = 0.0  # time spent waiting for the rate limiter
    retries: int = 0
    backoff_s: float = 0.0  # time spent waiting between retries

    def usage_record(self) -> dict[str, Any]:
        """Compact usage summary to store next to whatever the call produced."""
        return {
            "provider": self.provider,
            "model": self.model,
            **asdict(self.usage),
            "total_tokens": self.usage.total_tokens,
            "latency_s": round(self.latency_s, 3),
            "reasoning_effort": self.reasoning_effort,
            "throttled_s": round(self.throttled_s, 3),
            "retries": self.retries,
            "backoff_s": round(self.backoff_s, 3),
        }


class BaseProvider:
    """Shared call path for every backend: timing, usage, and the call log.

    Subclasses implement _call(), which makes one API request and returns the
    text and token usage.
    """

    name: str = "base"

    def __init__(
        self,
        model: str,
        *,
        role: str | None = None,
        call_log: Path | None = None,
        reasoning_effort: str | None = None,
        limiter: RateLimiter | None = None,
        retry: RetryPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.model = model
        self.role = role
        self.call_log = call_log
        self.reasoning_effort = reasoning_effort
        self.limiter = limiter
        self.retry = retry or RetryPolicy()
        self.sleep = sleep
        self._expected_output: float | None = None  # running average of output tokens

    def estimate_call_tokens(self, system: str, user: str, max_tokens: int) -> int:
        """Input estimate plus expected output (running average, capped at max_tokens)."""
        expected = self._expected_output if self._expected_output is not None else min(max_tokens, 1024)
        return estimate_tokens(system) + estimate_tokens(user) + int(min(expected, max_tokens))

    def _observe_output(self, output_tokens: int) -> None:
        if output_tokens <= 0:
            return
        prev = self._expected_output
        self._expected_output = output_tokens if prev is None else 0.7 * prev + 0.3 * output_tokens

    @property
    def effective_reasoning_effort(self) -> str | None:
        """The effort that is actually sent: only for models that support it."""
        return self.reasoning_effort if supports_reasoning_effort(self.model) else None

    def _call(self, system: str, user: str, *, json_mode: bool, max_tokens: int) -> tuple[str, Usage]:
        raise NotImplementedError

    def complete(
        self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = DEFAULT_MAX_TOKENS, tag: str | None = None
    ) -> Completion:
        estimate = self.estimate_call_tokens(system, user, max_tokens)
        reservation, throttled = self.limiter.acquire(estimate) if self.limiter else (None, 0.0)
        start = time.monotonic()
        text, usage, retries, backoff = self._call_with_retry(system, user, json_mode=json_mode, max_tokens=max_tokens)
        if reservation is not None:
            reservation.settle(usage.total_tokens or estimate)
        self._observe_output(usage.output_tokens)
        result = Completion(
            text, self.name, self.model, usage, time.monotonic() - start - backoff, self.effective_reasoning_effort,
            throttled, retries, backoff,
        )
        self._log_call(result, tag)
        return result

    def _call_with_retry(self, system: str, user: str, *, json_mode: bool, max_tokens: int) -> tuple[str, Usage, int, float]:
        backoff = 0.0
        for attempt in range(self.retry.max_retries + 1):
            try:
                text, usage = self._call(system, user, json_mode=json_mode, max_tokens=max_tokens)
                return text, usage, attempt, backoff
            except Exception as exc:  # SDK errors are classified by status code, not type
                decision = classify(exc)
                if not decision.retryable:  # wrapped so callers never handle vendor SDK exceptions
                    if isinstance(exc, LLMError):
                        raise
                    status = getattr(exc, "status_code", None)
                    raise LLMError(f"{self.name} call failed ({status or type(exc).__name__}): {exc}") from exc
                if decision.daily_limit:
                    raise DailyLimitError(f"{self.name} daily limit reached for {self.model}: {exc}", decision.retry_after_s) from exc
                if attempt == self.retry.max_retries:
                    raise LLMError(f"{self.name} call failed after {attempt} retries: {exc}") from exc
                delay = self.retry.delay(attempt, decision)
                self.sleep(delay)
                backoff += delay
        raise AssertionError("unreachable")

    def _log_call(self, result: Completion, tag: str | None) -> None:
        if self.call_log is None:
            return
        record = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "role": self.role, "tag": tag,
                  **result.usage_record()}
        self.call_log.parent.mkdir(parents=True, exist_ok=True)
        with self.call_log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")


Provider = BaseProvider


def load_dotenv(path: Path = REPO_ROOT / ".env") -> None:
    """Minimal .env reader: KEY=VALUE lines; never overrides existing variables.

    Unquoted values may carry an inline comment after whitespace (KEY=x  # note).
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if value[:1] in ("'", '"') and value[-1:] == value[:1] and len(value) >= 2:
            value = value[1:-1]
        else:
            value = re.split(r"(?:^|\s)#", value, maxsplit=1)[0].strip()
        if value:
            os.environ.setdefault(key.strip(), value)


class OpenAICompatibleProvider(BaseProvider):
    """OpenAI, and Groq through its OpenAI-compatible endpoint."""

    def __init__(self, name: str, model: str, api_key: str, base_url: str | None = None, *, client: Any = None, **kwargs: Any):
        super().__init__(model, **kwargs)
        self.name = name
        if client is None:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, base_url=base_url, max_retries=0)  # we retry ourselves
        self._client = client

    def _call(self, system: str, user: str, *, json_mode: bool, max_tokens: int) -> tuple[str, Usage]:
        kwargs: dict[str, Any] = {}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        if self.effective_reasoning_effort:
            kwargs["reasoning_effort"] = self.effective_reasoning_effort
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_completion_tokens=max_tokens,
            **kwargs,
        )
        text = resp.choices[0].message.content
        if not text:
            raise LLMError(f"{self.name} returned an empty response")
        u = getattr(resp, "usage", None)
        details = getattr(u, "completion_tokens_details", None)
        usage = Usage(
            input_tokens=getattr(u, "prompt_tokens", 0) or 0,
            output_tokens=getattr(u, "completion_tokens", 0) or 0,
            reasoning_tokens=getattr(details, "reasoning_tokens", None),
        )
        return text, usage


class AnthropicProvider(BaseProvider):
    name = "anthropic"

    def __init__(self, model: str, api_key: str, *, client: Any = None, **kwargs: Any):
        super().__init__(model, **kwargs)
        if client is None:
            from anthropic import Anthropic

            client = Anthropic(api_key=api_key, max_retries=0)  # we retry ourselves
        self._client = client

    def _call(self, system: str, user: str, *, json_mode: bool, max_tokens: int) -> tuple[str, Usage]:
        if json_mode:
            system += "\n\nRespond with a single JSON object and nothing else."
        resp = self._client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        text = "".join(block.text for block in resp.content if block.type == "text")
        if not text:
            raise LLMError("anthropic returned an empty response")
        u = getattr(resp, "usage", None)
        return text, Usage(input_tokens=getattr(u, "input_tokens", 0) or 0, output_tokens=getattr(u, "output_tokens", 0) or 0)


def _env(var: str) -> str | None:
    value = os.environ.get(var, "").strip()
    return value or None


def resolve_model(provider: str, role: str | None = None, model: str | None = None) -> str:
    """Explicit model, else the role's env var, else LLM_MODEL, else the role default, else the provider default."""
    if role is not None and role not in ROLE_MODEL_VARS:
        raise LLMError(f"unknown role {role!r}; choose from {sorted(ROLE_MODEL_VARS)}")
    role_model = _env(ROLE_MODEL_VARS[role]) if role else None
    role_default = ROLE_DEFAULT_MODELS.get(role or "", {}).get(provider)
    return model or role_model or _env("LLM_MODEL") or role_default or DEFAULT_MODELS[provider]


def supports_reasoning_effort(model: str) -> bool:
    return "gpt-oss" in model.lower()


def resolve_reasoning_effort(role: str | None = None, effort: str | None = None) -> str | None:
    """Explicit effort, else the role's env var, else LLM_REASONING_EFFORT, else the role default."""
    value = (
        effort
        or (_env(ROLE_EFFORT_VARS[role]) if role in ROLE_EFFORT_VARS else None)
        or _env("LLM_REASONING_EFFORT")
        or ROLE_DEFAULT_EFFORT.get(role or "")
    )
    if value is None:
        return None
    value = value.strip().lower()
    if value not in REASONING_EFFORTS:
        raise LLMError(f"reasoning effort must be one of {REASONING_EFFORTS}, got {value!r}")
    return value


def _limit(var: str, default: int | None) -> int | None:
    value = _env(var)
    if value is None:
        return default
    if value.lower() in ("0", "off", "none"):
        return None
    return int(value)


def build_limiter(provider: str) -> RateLimiter | None:
    default_tpm, default_rpm = DEFAULT_RATE_LIMITS.get(provider, (None, None))
    tpm, rpm = _limit("LLM_TPM_LIMIT", default_tpm), _limit("LLM_RPM_LIMIT", default_rpm)
    if not tpm and not rpm:
        return None
    return RateLimiter(
        int(tpm * RATE_LIMIT_HEADROOM) if tpm else None,
        max(1, int(rpm * RATE_LIMIT_HEADROOM)) if rpm else None,
    )


def get_provider(
    name: str | None = None, model: str | None = None, role: str | None = None, reasoning_effort: str | None = None
) -> Provider:
    """Build the provider named by `name` or LLM_PROVIDER, with the model for `role`."""
    load_dotenv()
    name = (name or os.environ.get("LLM_PROVIDER") or "").strip().lower()
    if name not in DEFAULT_MODELS:
        raise LLMError(f"LLM_PROVIDER must be one of {sorted(DEFAULT_MODELS)}, got {name!r}")
    model = resolve_model(name, role, model)
    api_key = os.environ.get(KEY_VARS[name])
    if not api_key:
        raise LLMError(f"{KEY_VARS[name]} is not set (add it to .env)")
    log_path = _env("LLM_CALL_LOG")
    common: dict[str, Any] = {
        "role": role,
        "call_log": Path(log_path) if log_path else DEFAULT_CALL_LOG,
        "reasoning_effort": resolve_reasoning_effort(role, reasoning_effort),
        "limiter": build_limiter(name),
    }
    if name == "anthropic":
        return AnthropicProvider(model, api_key, **common)
    return OpenAICompatibleProvider(name, model, api_key, GROQ_BASE_URL if name == "groq" else None, **common)


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json(text: str) -> dict[str, Any]:
    """Parse a JSON object from model output, tolerating code fences or stray prose."""
    cleaned = _FENCE_RE.sub("", text.strip())
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise LLMError(f"no JSON object in model output: {text[:200]!r}") from None
        try:
            value = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as e:
            raise LLMError(f"invalid JSON in model output: {e}") from None
    if not isinstance(value, dict):
        raise LLMError("model output is JSON but not an object")
    return value


def complete_json(
    llm: Provider, system: str, user: str, *, max_tokens: int = DEFAULT_MAX_TOKENS, tag: str | None = None
) -> tuple[dict[str, Any], Completion]:
    result = llm.complete(system, user, json_mode=True, max_tokens=max_tokens, tag=tag)
    return parse_json(result.text), result
