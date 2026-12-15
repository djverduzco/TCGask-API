from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field


def _as_utc(value: datetime | None) -> datetime | None:
    # SQLite devuelve fechas sin zona horaria; todas se guardan en UTC.
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


UtcDatetime = Annotated[datetime, AfterValidator(_as_utc)]


class ClientCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100, examples=["Tienda Pikachu GDL"])
    email: str | None = Field(
        default=None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", examples=["dev@ejemplo.com"]
    )


class ClientCreated(BaseModel):
    client_id: str
    api_key: str
    key_id: str
    expires_at: UtcDatetime
    warning: str = "Guarde esta llave: no se volverá a mostrar."


class ApiKeyCreate(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)


class ApiKeyCreated(BaseModel):
    key_id: str
    api_key: str
    name: str | None
    expires_at: UtcDatetime
    warning: str = "Guarde esta llave: no se volverá a mostrar."


class ApiKeyInfo(BaseModel):
    key_id: str
    name: str | None
    prefix: str
    created_at: UtcDatetime
    expires_at: UtcDatetime
    revoked: bool
    last_used_at: UtcDatetime | None


class ApiKeyList(BaseModel):
    results: list[ApiKeyInfo]


class ValidateResponse(BaseModel):
    # Nombres en español, tal como se definió el contrato interno en la Etapa 3.
    valida: bool
    cliente_id: str
    expira_en: UtcDatetime
