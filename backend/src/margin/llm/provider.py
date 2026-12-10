"""The single entry point for LLM calls. No other module imports a vendor SDK.

Pick a provider with LLM_PROVIDER (groq | openai | anthropic) and optionally a
model with LLM_MODEL. Keys come from GROQ_API_KEY, OPENAI_API_KEY, or
ANTHROPIC_API_KEY. A .env file at the repo root is read if present; real
environment variables take precedence.

    llm = get_provider()
    text = llm.complete(system="...", user="...")
    data = complete_json(llm, system="...", user="...")
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Protocol

REPO_ROOT = Path(__file__).resolve().parents[4]

DEFAULT_MODELS: dict[str, str] = {
    "groq": "llama-3.3-70b-versatile",
    "openai": "gpt-4.1",
    "anthropic": "claude-sonnet-5-5",
}
KEY_VARS: dict[str, str] = {
    "groq": "GROQ_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
}
GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_MAX_TOKENS = 4096


class LLMError(RuntimeError):
    pass


class Provider(Protocol):
    name: str
    model: str

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = DEFAULT_MAX_TOKENS) -> str: ...


def load_dotenv(path: Path = REPO_ROOT / ".env") -> None:
    """Minimal .env reader: KEY=VALUE lines; never overrides existing variables."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)


class OpenAICompatibleProvider:
    """OpenAI, and Groq through its OpenAI-compatible endpoint."""

    def __init__(self, name: str, model: str, api_key: str, base_url: str | None = None):
        from openai import OpenAI

        self.name, self.model = name, model
        self._client = OpenAI(api_key=api_key, base_url=base_url)

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
        kwargs: dict[str, Any] = {}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        resp = self._client.chat.completions.create(
            model=self.model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            max_completion_tokens=max_tokens,
            **kwargs,
        )
        text = resp.choices[0].message.content
        if not text:
            raise LLMError(f"{self.name} returned an empty response")
        return text


class AnthropicProvider:
    def __init__(self, model: str, api_key: str):
        from anthropic import Anthropic

        self.name, self.model = "anthropic", model
        self._client = Anthropic(api_key=api_key)

    def complete(self, system: str, user: str, *, json_mode: bool = False, max_tokens: int = DEFAULT_MAX_TOKENS) -> str:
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
        return text


def get_provider(name: str | None = None, model: str | None = None) -> Provider:
    """Build the provider named by `name` or LLM_PROVIDER."""
    load_dotenv()
    name = (name or os.environ.get("LLM_PROVIDER") or "").strip().lower()
    if name not in DEFAULT_MODELS:
        raise LLMError(f"LLM_PROVIDER must be one of {sorted(DEFAULT_MODELS)}, got {name!r}")
    model = model or os.environ.get("LLM_MODEL") or DEFAULT_MODELS[name]
    api_key = os.environ.get(KEY_VARS[name])
    if not api_key:
        raise LLMError(f"{KEY_VARS[name]} is not set (add it to .env)")
    if name == "anthropic":
        return AnthropicProvider(model, api_key)
    return OpenAICompatibleProvider(name, model, api_key, GROQ_BASE_URL if name == "groq" else None)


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


def complete_json(llm: Provider, system: str, user: str, *, max_tokens: int = DEFAULT_MAX_TOKENS) -> dict[str, Any]:
    return parse_json(llm.complete(system, user, json_mode=True, max_tokens=max_tokens))
