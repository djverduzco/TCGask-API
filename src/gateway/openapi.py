"""Modelos y respuestas que documentan el contrato público en /docs.

El gateway no transforma las respuestas: solo las describe. Los esquemas se
importan de cada servicio para que la documentación no se desfase del código.
"""

from typing import Any

from pydantic import BaseModel, Field

from auth_service.schemas.auth import ApiKeyCreate, ApiKeyCreated, ApiKeyList, ClientCreate, ClientCreated
from catalog_service.schemas.catalog import CardDetail, CardSummary, SetDetail, SetSummary
from ocr_service.schemas.scan import RecognitionInfo
from prices_service.schemas.prices import CardPrices
from tcgask_common.errors import ErrorResponse
from tcgask_common.pagination import Page

__all__ = [
    "ApiKeyCreate",
    "ApiKeyCreated",
    "ApiKeyList",
    "CardDetail",
    "CardPrices",
    "ClientCreate",
    "ClientCreated",
    "Page",
    "CardSummary",
    "SetDetail",
    "SetSummary",
    "ScanResult",
    "errors",
]


class ScanResult(BaseModel):
    """Respuesta de POST /api/v1/cards/scan."""

    card: CardDetail
    prices: CardPrices | None = Field(description="null si TCGdex no tiene precios de la carta")
    recognition: RecognitionInfo
    notice: str | None = None
    timings: dict[str, int] | None = Field(
        default=None, description="Milisegundos por etapa", examples=[{"ocr_ms": 1823, "catalog_ms": 84, "prices_ms": 42}]
    )


_ERRORS: dict[int, tuple[str, str, str]] = {
    400: ("invalid_request", "Parámetros inválidos.", "Parámetro inválido: limit. Input should be less than or equal to 100"),
    401: ("unauthorized", "Llave ausente, inválida, expirada o revocada.", "Falta el encabezado X-API-Key."),
    404: ("card_not_found", "La carta o el recurso no existe.", "La carta base1-999 no existe."),
    413: ("image_too_large", "La imagen supera 5 MB.", "La imagen supera 5 MB."),
    422: (
        "low_confidence",
        "El OCR no alcanzó el umbral de confianza (o `card_back` si la foto es el reverso de la carta).",
        "No se pudo identificar la carta. Envíe otra fotografía.",
    ),
    429: ("rate_limited", "Se superó el límite de solicitudes (incluye Retry-After).", "Se superaron 60 solicitudes por minuto con la misma llave."),
    502: ("upstream_error", "TCGdex respondió con error y no hay respaldo.", "TCGdex respondió con error."),
    503: ("service_unavailable", "Servicio sin réplicas disponibles o circuit breaker abierto.", "El servicio catalog no está disponible."),
    504: ("upstream_timeout", "TCGdex o un servicio no respondió a tiempo.", "TCGdex no respondió a tiempo."),
}


def errors(*codes: int) -> dict[int | str, dict[str, Any]]:
    """Respuestas de error documentadas para un endpoint."""
    out: dict[int | str, dict[str, Any]] = {}
    for status in codes:
        code, description, message = _ERRORS[status]
        out[status] = {
            "model": ErrorResponse,
            "description": description,
            "content": {"application/json": {"example": {"error": {"code": code, "message": message}}}},
        }
    return out
