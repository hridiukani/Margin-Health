"""Model prices from pricing.toml, and cost estimates from token counts."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

PRICING_FILE = Path(__file__).with_name("pricing.toml")


@dataclass(frozen=True)
class Price:
    input_per_mtok: float
    output_per_mtok: float

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * self.input_per_mtok + output_tokens * self.output_per_mtok) / 1_000_000


def load_prices(path: Path = PRICING_FILE) -> dict[str, Price]:
    with path.open("rb") as f:
        table = tomllib.load(f).get("models", {})
    return {model: Price(float(p["input"]), float(p["output"])) for model, p in table.items()}


def estimate_cost(model: str, input_tokens: int, output_tokens: int, prices: dict[str, Price] | None = None) -> float | None:
    """USD cost, or None if the model has no price (never silently 0)."""
    price = (prices if prices is not None else load_prices()).get(model)
    return None if price is None else price.cost(input_tokens, output_tokens)
