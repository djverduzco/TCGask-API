from typing import Literal

from pydantic import BaseModel, ConfigDict

Market = Literal["tcgplayer", "cardmarket"]


class MarketPrice(BaseModel):
    market: Market
    currency: str
    variant: str
    updated: str | None = None
    # TCGplayer
    low: float | None = None
    mid: float | None = None
    high: float | None = None
    market_price: float | None = None
    direct_low: float | None = None
    # Cardmarket
    avg: float | None = None
    trend: float | None = None
    avg1: float | None = None
    avg7: float | None = None
    avg30: float | None = None


class CardPrices(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "card_id": "base1-4",
                    "source": "TCGdex",
                    "as_of": "2026-12-14T10:30:00Z",
                    "stale": False,
                    "markets": [
                        {"market": "tcgplayer", "currency": "USD", "variant": "holofoil", "low": 300.0, "mid": 420.0, "high": 900.0, "market_price": 410.5},
                        {"market": "cardmarket", "currency": "EUR", "variant": "normal", "avg": 350.5, "low": 200.0, "trend": 380.25},
                    ],
                }
            ]
        }
    )

    card_id: str
    source: str = "TCGdex"
    as_of: str
    stale: bool
    markets: list[MarketPrice]
    notice: str | None = None
