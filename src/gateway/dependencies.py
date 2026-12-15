from fastapi import Header, Request

from .services.security import enforce_ip_limit, enforce_rate_limit, validate_api_key


async def require_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key", description="Llave del cliente"),
) -> str:
    client_id, key_hash = await validate_api_key(request, x_api_key)
    await enforce_rate_limit(request, key_hash)
    request.state.client_id = client_id
    return client_id


async def limit_registrations(request: Request) -> None:
    """Límite por IP para POST /clients (público): evita registros masivos."""
    await enforce_ip_limit(request, "clients", request.app.state.settings.registrations_per_hour, 3600)
