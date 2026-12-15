from sqlalchemy.ext.asyncio import AsyncSession

from tcgask_common.models import Client


async def create(session: AsyncSession, client_id: str, name: str, email: str | None) -> Client:
    client = Client(id=client_id, name=name, email=email)
    session.add(client)
    await session.flush()
    return client
