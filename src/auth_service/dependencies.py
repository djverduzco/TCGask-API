from collections.abc import AsyncIterator

from fastapi import Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from tcgask_common.errors import ApiError


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessions() as session:
        yield session


def get_client_id(x_cliente_id: str | None = Header(default=None, alias="X-Cliente-ID")) -> str:
    """El gateway valida la llave y envía el id del cliente; nunca la llave."""
    if not x_cliente_id:
        raise ApiError(401, "unauthorized", "Falta la identidad del cliente.")
    return x_cliente_id
