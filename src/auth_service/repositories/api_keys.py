from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from tcgask_common.models import ApiKey


async def add(session: AsyncSession, key: ApiKey) -> ApiKey:
    session.add(key)
    await session.flush()
    return key


async def get_by_hash(session: AsyncSession, key_hash: str) -> ApiKey | None:
    result = await session.execute(select(ApiKey).where(ApiKey.key_hash == key_hash))
    return result.scalar_one_or_none()


async def get_owned(session: AsyncSession, key_id: str, client_id: str) -> ApiKey | None:
    """Autorización a nivel de objeto: solo devuelve llaves del propio cliente."""
    result = await session.execute(
        select(ApiKey).where(ApiKey.id == key_id, ApiKey.client_id == client_id)
    )
    return result.scalar_one_or_none()


async def list_for_client(session: AsyncSession, client_id: str) -> list[ApiKey]:
    result = await session.execute(
        select(ApiKey).where(ApiKey.client_id == client_id).order_by(ApiKey.created_at)
    )
    return list(result.scalars())


async def count_active(session: AsyncSession, client_id: str, now: datetime) -> int:
    result = await session.execute(
        select(func.count())
        .select_from(ApiKey)
        .where(ApiKey.client_id == client_id, ApiKey.revoked_at.is_(None), ApiKey.expires_at > now)
    )
    return int(result.scalar_one())
