"""Historial de precios en la tabla prices (best-effort)."""

import logging
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tcgask_common.card_repository import upsert_card
from tcgask_common.models import Price

logger = logging.getLogger(__name__)


def _reference_price(m: dict) -> float | None:
    """Precio representativo: market_price (TCGplayer) o trend (Cardmarket)."""
    for field in ("market_price", "trend", "mid", "avg", "low"):
        if m.get(field) is not None:
            return m[field]
    return None


async def save_snapshot(
    sessions: async_sessionmaker[AsyncSession] | None, card_detail: dict, markets: list[dict]
) -> None:
    if sessions is None or not markets:
        return
    try:
        async with sessions() as session, session.begin():
            await upsert_card(session, card_detail)
            for m in markets:
                value = _reference_price(m)
                if value is None:
                    continue
                session.add(
                    Price(
                        card_id=card_detail["id"],
                        condition=m["variant"],
                        price=Decimal(str(value)).quantize(Decimal("0.01")),
                        currency=m["currency"],
                        source=m["market"],
                    )
                )
    except Exception:
        logger.warning("No se pudo guardar el historial de precios de %s", card_detail["id"], exc_info=True)
