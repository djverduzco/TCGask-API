"""Modelo de datos (Etapa 4): clients, api_keys, cards y prices.

cards 1:N prices; clients 1:N api_keys.
"""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Client(Base):
    __tablename__ = "clients"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str | None] = mapped_column(String(254), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    api_keys: Mapped[list["ApiKey"]] = relationship(back_populates="client")


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id", ondelete="CASCADE"), index=True)
    name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # Solo se guarda el hash SHA-256 (RNF-E3-08); el prefijo ayuda a identificarla.
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(12))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    client: Mapped[Client] = relationship(back_populates="api_keys")


class Card(Base):
    __tablename__ = "cards"

    id: Mapped[str] = mapped_column(String(50), primary_key=True)  # id de TCGdex, ej. base1-4
    name: Mapped[str] = mapped_column(String(150), index=True)
    set_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    number: Mapped[str | None] = mapped_column(String(20), nullable=True)
    hp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rarity: Mapped[str | None] = mapped_column(String(60), nullable=True)
    attacks_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    weakness_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    resistance_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    retreat_cost: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    prices: Mapped[list["Price"]] = relationship(back_populates="card")


class Price(Base):
    __tablename__ = "prices"
    __table_args__ = (Index("ix_prices_card_fetched", "card_id", "fetched_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    card_id: Mapped[str] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"))
    condition: Mapped[str] = mapped_column(String(40))  # variante: normal, holofoil, reverse...
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(3))  # ISO 4217
    source: Mapped[str] = mapped_column(String(20))  # tcgplayer | cardmarket
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    card: Mapped[Card] = relationship(back_populates="prices")
