"""Lógica de negocio de clientes y llaves de API."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from tcgask_common.errors import ApiError
from tcgask_common.models import ApiKey

from ..config import Settings
from ..repositories import api_keys as keys_repo
from ..repositories import clients as clients_repo

KEY_PREFIX = "tcg_"


def generate_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def _aware(dt: datetime) -> datetime:
    # SQLite no guarda la zona horaria; se asume UTC.
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _issue_key(
    session: AsyncSession, client_id: str, days: int, name: str | None
) -> tuple[ApiKey, str]:
    raw = generate_key()
    key = ApiKey(
        id=new_id("key"),
        client_id=client_id,
        name=name,
        key_hash=hash_key(raw),
        prefix=raw[:8],
        created_at=_now(),
        expires_at=_now() + timedelta(days=days),
    )
    await keys_repo.add(session, key)
    return key, raw


async def register_client(
    session: AsyncSession, settings: Settings, name: str, email: str | None
) -> tuple[str, ApiKey, str]:
    client = await clients_repo.create(session, new_id("cli"), name, email)
    key, raw = await _issue_key(session, client.id, settings.key_default_days, "default")
    await session.commit()
    return client.id, key, raw


async def create_key(
    session: AsyncSession, settings: Settings, client_id: str, name: str | None, days: int | None
) -> tuple[ApiKey, str]:
    active = await keys_repo.count_active(session, client_id, _now())
    if active >= settings.max_active_keys_per_client:
        raise ApiError(
            400,
            "invalid_request",
            f"Se alcanzó el máximo de {settings.max_active_keys_per_client} llaves activas.",
        )
    key, raw = await _issue_key(session, client_id, days or settings.key_default_days, name)
    await session.commit()
    return key, raw


async def list_keys(session: AsyncSession, client_id: str) -> list[ApiKey]:
    return await keys_repo.list_for_client(session, client_id)


async def revoke_key(session: AsyncSession, client_id: str, key_id: str) -> ApiKey:
    key = await keys_repo.get_owned(session, key_id, client_id)
    if key is None:
        # 404 también si existe pero es de otro cliente (no revelar su existencia).
        raise ApiError(404, "not_found", "La llave no existe.")
    if key.revoked_at is None:
        key.revoked_at = _now()
        await session.commit()
    return key


async def validate_key(session: AsyncSession, raw_key: str) -> ApiKey:
    if not raw_key or not raw_key.startswith(KEY_PREFIX):
        raise ApiError(401, "unauthorized", "Llave inválida.")
    digest = hash_key(raw_key)
    key = await keys_repo.get_by_hash(session, digest)
    # Comparación en tiempo constante (hmac.compare_digest).
    if key is None or not hmac.compare_digest(key.key_hash, digest):
        raise ApiError(401, "unauthorized", "Llave inválida.")
    if key.revoked_at is not None:
        raise ApiError(401, "unauthorized", "La llave fue revocada.")
    if _aware(key.expires_at) <= _now():
        raise ApiError(401, "unauthorized", "La llave expiró.")
    key.last_used_at = _now()
    await session.commit()
    return key


def is_revoked(key: ApiKey) -> bool:
    return key.revoked_at is not None
