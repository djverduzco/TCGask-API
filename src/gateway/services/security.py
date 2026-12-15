"""Validación de la llave (caché 60 s) y límite de 60 solicitudes por minuto."""

import hashlib
import time

from fastapi import Request

from tcgask_common.errors import ApiError

from .proxy import call_upstream


def hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def validate_api_key(request: Request, raw_key: str | None) -> tuple[str, str]:
    """Devuelve (client_id, key_hash). Lanza 401 si la llave no es válida."""
    if not raw_key:
        raise ApiError(401, "unauthorized", "Falta el encabezado X-API-Key.")
    key_hash = hash_key(raw_key)
    cache = request.app.state.cache
    cache_key = f"auth:validate:{key_hash}"  # en caché se usa el hash, nunca la llave

    cached = await cache.get_json(cache_key)
    if cached:
        return cached["cliente_id"], key_hash

    resp = await call_upstream(
        request.app.state.http,
        request.app.state.upstreams["auth"],
        "GET",
        "/internal/validate",
        headers={"X-API-Key": raw_key, "X-Request-ID": request.state.request_id},
    )
    if resp.status_code != 200:
        raise ApiError(401, "unauthorized", "Llave ausente, inválida, expirada o revocada.")
    data = resp.json()
    await cache.set_json(cache_key, data, request.app.state.settings.validation_cache_ttl)
    return data["cliente_id"], key_hash


async def enforce_rate_limit(request: Request, key_hash: str) -> None:
    """Ventana fija de 60 s por llave, compartida entre réplicas vía Redis."""
    limit = request.app.state.settings.rate_limit_per_minute
    now = int(time.time())
    window = now // 60
    count = await request.app.state.cache.incr(f"ratelimit:{key_hash}:{window}", 60)
    request.state.rate_limit_remaining = max(limit - count, 0)
    if count > limit:
        retry_after = 60 - (now % 60)
        raise ApiError(
            429,
            "rate_limited",
            f"Se superaron {limit} solicitudes por minuto con la misma llave.",
            headers={"Retry-After": str(retry_after)},
        )


def client_ip(request: Request) -> str:
    header = request.app.state.settings.client_ip_header
    if header and (value := request.headers.get(header)):
        return value.split(",")[0].strip()  # IP real enviada por el proxy de confianza
    return request.client.host if request.client else "desconocida"


async def enforce_ip_limit(request: Request, scope: str, limit: int, window: int) -> None:
    """Ventana fija por IP (p. ej. registros por hora), compartida vía Redis."""
    now = int(time.time())
    bucket = now // window
    count = await request.app.state.cache.incr(f"ratelimit:{scope}:{client_ip(request)}:{bucket}", window)
    if count > limit:
        raise ApiError(
            429,
            "rate_limited",
            f"Se superó el límite de {limit} registros por hora desde esta IP.",
            headers={"Retry-After": str(window - (now % window))},
        )
