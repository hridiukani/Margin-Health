import pytest

from margin.evals.pricing import Price, estimate_cost, load_prices


def test_groq_prices_are_configured():
    prices = load_prices()
    assert prices["openai/gpt-oss-120b"] == Price(0.33, 0.71)
    assert prices["openai/gpt-oss-20b"] == Price(0.17, 0.36)
    assert prices["qwen/qwen3.8-27b"] == Price(0.80, 4.00)


def test_cost_per_million_tokens():
    # 1,000 input + 250 output tokens on qwen: 1000*0.80/1e6 + 250*4.00/1e6
    assert estimate_cost("qwen/qwen3.8-27b", 1000, 250) == pytest.approx(0.0018)


def test_unknown_model_has_no_cost():
    assert estimate_cost("mystery-model", 1000, 1000) is None
