from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_session
from ..schemas.auth import ClientCreate, ClientCreated
from ..services import keys as key_service

router = APIRouter(prefix="/api/v1/clients", tags=["clientes"])


@router.post("", response_model=ClientCreated, status_code=status.HTTP_201_CREATED)
async def register_client(
    body: ClientCreate, request: Request, session: AsyncSession = Depends(get_session)
) -> ClientCreated:
    """Registra un cliente y devuelve su primera llave (se muestra una sola vez)."""
    client_id, key, raw = await key_service.register_client(
        session, request.app.state.settings, body.name, body.email
    )
    return ClientCreated(client_id=client_id, api_key=raw, key_id=key.id, expires_at=key.expires_at)
