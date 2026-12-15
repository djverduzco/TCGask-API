"""Precios de TCGplayer (USD) y Cardmarket (EUR) tomados de TCGdex."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tcgask_common.cache import Cache, cached_with_backup
from tcgask_common.errors import ApiError
from tcgask_common.tcgdex import TcgdexClient, map_card_detail

from ..config import Settings
from ..repositories.prices import save_snapshot

_TCGPLAYER_FIELDS = {
    "lowPrice": "low",
    "midPrice": "mid",
    "highPrice": "high",
    "marketPrice": "market_price",
    "directLowPrice": "direct_low",
}
_CARDMARKET_FIELDS = ("avg", "low", "trend", "avg1", "avg7", "avg30")


def map_pricing(pricing: dict | None) -> list[dict]:
    """Convierte el objeto pricing de TCGdex en una lista de mercados/variantes."""
    if not pricing:
        return []
    markets: list[dict] = []

    tcgplayer = pricing.get("tcgplayer") or {}
    for variant, values in tcgplayer.items():
        if not isinstance(values, dict):
            continue  # 'updated', 'unit', etc.
        entry = {
            "market": "tcgplayer",
            "currency": tcgplayer.get("unit") or "USD",
            "variant": variant,
            "updated": tcgplayer.get("updated"),
        }
        entry.update({ours: values.get(theirs) for theirs, ours in _TCGPLAYER_FIELDS.items()})
        markets.append(entry)

    cardmarket = pricing.get("cardmarket") or {}
    if cardmarket:
        for variant, suffix in (("normal", ""), ("holo", "-holo")):
            values = {f: cardmarket.get(f + suffix) for f in _CARDMARKET_FIELDS}
            if all(v is None for v in values.values()):
                continue
            markets.append(
                {
                    "market": "cardmarket",
                    "currency": cardmarket.get("unit") or "EUR",
                    "variant": variant,
                    "updated": cardmarket.get("updated"),
                    **values,
                }
            )
    return markets


class PricesService:
    def __init__(
        self,
        tcgdex: TcgdexClient,
        cache: Cache,
        settings: Settings,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self.tcgdex = tcgdex
        self.cache = cache
        self.settings = settings
        self.sessions = sessions

    async def get_prices(self, card_id: str, market: str | None) -> dict:
        fetched: dict = {}

        async def fetch():
            # Los precios no dependen del idioma; se consulta la versión en inglés.
            card = await self.tcgdex.get("en", f"cards/{card_id}")
            if card is None:
                raise ApiError(404, "card_not_found", f"La carta {card_id} no existe.")
            markets = map_pricing(card.get("pricing"))
            fetched["card"] = map_card_detail(card)
            return markets

        markets, stale, as_of = await cached_with_backup(
            self.cache,
            f"prices:card:{card_id}",
            self.settings.prices_ttl,
            self.settings.backup_ttl,
            fetch,
        )
        if fetched:
            await save_snapshot(self.sessions, fetched["card"], markets)

        if market:
            markets = [m for m in markets if m["market"] == market]
        notice = None if markets else "TCGdex no tiene precios para esta carta."
        return {
            "card_id": card_id,
            "source": "TCGdex",
            "as_of": as_of,
            "stale": stale,
            "markets": markets,
            "notice": notice,
        }
