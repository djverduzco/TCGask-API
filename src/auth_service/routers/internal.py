from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_session
from ..schemas.auth import ValidateResponse
from ..services import keys as key_service

router = APIRouter(prefix="/internal", tags=["interno"], include_in_schema=False)


@router.get("/validate", response_model=ValidateResponse)
async def validate(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    session: AsyncSession = Depends(get_session),
) -> ValidateResponse:
    """Uso exclusivo del gateway dentro de la red privada del clúster."""
    key = await key_service.validate_key(session, x_api_key or "")
    return ValidateResponse(valida=True, cliente_id=key.client_id, expira_en=key.expires_at)
