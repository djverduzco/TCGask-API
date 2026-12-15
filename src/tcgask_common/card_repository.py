"""Acceso a la tabla cards, compartido por catálogo y precios."""

import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .models import Card, utcnow

logger = logging.getLogger(__name__)


async def upsert_card(session: AsyncSession, detail: dict) -> Card:
    card = await session.get(Card, detail["id"])
    if card is None:
        card = Card(id=detail["id"])
        session.add(card)
    card.name = detail.get("name") or detail["id"]
    card.set_name = detail.get("set")
    card.number = detail.get("number")
    card.hp = detail.get("hp")
    card.rarity = detail.get("rarity")
    card.attacks_json = detail.get("attacks")
    card.weakness_json = detail.get("weakness")
    card.resistance_json = detail.get("resistance")
    card.retreat_cost = detail.get("retreat_cost")
    card.updated_at = utcnow()
    return card


async def save_card_best_effort(sessions: async_sessionmaker[AsyncSession] | None, detail: dict) -> None:
    """Guarda la carta sin romper la respuesta si la base de datos falla."""
    if sessions is None:
        return
    try:
        async with sessions() as session, session.begin():
            await upsert_card(session, detail)
    except Exception:
        logger.warning("No se pudo guardar la carta %s en la BD", detail.get("id"), exc_info=True)
