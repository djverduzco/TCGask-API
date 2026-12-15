from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_client_id, get_session
from ..schemas.auth import ApiKeyCreate, ApiKeyCreated, ApiKeyInfo, ApiKeyList
from ..services import keys as key_service

router = APIRouter(prefix="/api/v1/api-keys", tags=["llaves"])


@router.post("", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    request: Request,
    body: ApiKeyCreate | None = None,
    client_id: str = Depends(get_client_id),
    session: AsyncSession = Depends(get_session),
) -> ApiKeyCreated:
    body = body or ApiKeyCreate()
    key, raw = await key_service.create_key(
        session, request.app.state.settings, client_id, body.name, body.expires_in_days
    )
    return ApiKeyCreated(key_id=key.id, api_key=raw, name=key.name, expires_at=key.expires_at)


@router.get("", response_model=ApiKeyList)
async def list_api_keys(
    client_id: str = Depends(get_client_id), session: AsyncSession = Depends(get_session)
) -> ApiKeyList:
    keys = await key_service.list_keys(session, client_id)
    return ApiKeyList(
        results=[
            ApiKeyInfo(
                key_id=k.id,
                name=k.name,
                prefix=k.prefix,
                created_at=k.created_at,
                expires_at=k.expires_at,
                revoked=key_service.is_revoked(k),
                last_used_at=k.last_used_at,
            )
            for k in keys
        ]
    )


@router.delete("/{key_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_api_key(
    key_id: str,
    request: Request,
    client_id: str = Depends(get_client_id),
    session: AsyncSession = Depends(get_session),
) -> Response:
    key = await key_service.revoke_key(session, client_id, key_id)
    # Invalida la caché de validación del gateway para que la revocación sea inmediata.
    await request.app.state.cache.delete(f"auth:validate:{key.key_hash}")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
