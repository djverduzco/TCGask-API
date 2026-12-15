"""Conexión asíncrona a la base de datos con SQLAlchemy 2.x."""

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def build_engine(url: str) -> AsyncEngine:
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("postgresql"):
        kwargs.update(pool_size=5, max_overflow=5)
    return create_async_engine(url, **kwargs)


def build_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


async def create_all(engine: AsyncEngine) -> None:
    """Crea las tablas sin Alembic (solo desarrollo rápido y pruebas)."""
    from . import models  # noqa: F401  (registra los modelos)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
