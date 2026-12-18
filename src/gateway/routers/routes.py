"""Tabla de rutas públicas del gateway (Tabla 7 y Tabla 9 de la Etapa 3).

Cada ruta se declara explícitamente para que /docs muestre el contrato completo
(parámetros, cuerpos, respuestas y errores). El gateway solo valida la llave,
aplica los límites y reenvía la solicitud: no transforma las respuestas.
"""

from typing import Literal

from fastapi import APIRouter, Depends, Path, Query, Request

from tcgask_common.errors import ApiError

from ..dependencies import limit_registrations, require_api_key
from ..openapi import (
    ApiKeyCreate,
    ApiKeyCreated,
    ApiKeyList,
    CardDetail,
    CardPrices,
    CardSummary,
    ClientCreate,
    ClientCreated,
    Page,
    ScanResult,
    SetDetail,
    SetSummary,
    errors,
)
from ..services.proxy import forward

Lang = Literal["es", "en"]
MAX_SCAN_BODY = 5 * 1024 * 1024 + 64 * 1024  # 5 MB + margen del multipart
ID_PATTERN = r"^[A-Za-z0-9.\-]{1,50}$"

public = APIRouter(prefix="/api/v1")
protected = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_key)])

# Errores que puede devolver cualquier endpoint protegido.
COMMON = (401, 429, 503, 504)


def _up(request: Request, name: str):
    return request.app.state.upstreams[name]


# ---------------- Autenticación ----------------
@public.post(
    "/clients",
    status_code=201,
    tags=["clientes"],
    summary="Registra un cliente y devuelve su primera llave",
    description="La llave se muestra una sola vez. Límite de registros por IP (10 por hora por defecto).",
    responses={201: {"model": ClientCreated}, **errors(400, 429, 503)},
    dependencies=[Depends(limit_registrations)],
)
async def register_client(request: Request, body: ClientCreate):  # noqa: ARG001 (se valida y se reenvía)
    return await forward(request, _up(request, "auth"))


@protected.post(
    "/api-keys",
    status_code=201,
    tags=["llaves"],
    summary="Genera una llave adicional",
    responses={201: {"model": ApiKeyCreated}, **errors(400, *COMMON)},
)
async def create_api_key(request: Request, body: ApiKeyCreate | None = None):  # noqa: ARG001
    return await forward(request, _up(request, "auth"))


@protected.get(
    "/api-keys",
    tags=["llaves"],
    summary="Lista las llaves del cliente (sin mostrar su valor)",
    responses={200: {"model": ApiKeyList}, **errors(*COMMON)},
)
async def list_api_keys(request: Request):
    return await forward(request, _up(request, "auth"))


@protected.delete(
    "/api-keys/{key_id}",
    status_code=204,
    tags=["llaves"],
    summary="Revoca una llave propia",
    description="Responde 404 si la llave no existe o pertenece a otro cliente.",
    responses={204: {"description": "Llave revocada"}, **errors(404, *COMMON)},
)
async def revoke_api_key(request: Request, key_id: str):
    return await forward(request, _up(request, "auth"))


# ---------------- OCR (antes de /cards/{card_id}) ----------------
_SCAN_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["image"],
                    "properties": {
                        "image": {"type": "string", "format": "binary", "description": "JPEG, PNG o WebP, máx. 5 MB"},
                        "lang": {"type": "string", "enum": ["es", "en"], "default": "es"},
                    },
                }
            }
        },
    }
}


# El cuerpo multipart se documenta con openapi_extra y se reenvía sin leerlo aquí,
# para que el gateway no procese la imagen (eso le toca al servicio OCR).
@protected.post(
    "/cards/scan",
    tags=["escaneo"],
    summary="Identifica una carta por imagen",
    description="Una carta por foto. Confianza mínima 0.70 (configurable). Tarda de 2 a 5 s.",
    openapi_extra=_SCAN_BODY,
    responses={200: {"model": ScanResult}, **errors(400, 404, 413, 422, *COMMON)},
)
async def scan_card(request: Request):
    # Corte temprano: no se reenvían cuerpos muy por encima de 5 MB.
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > MAX_SCAN_BODY:
        raise ApiError(413, "image_too_large", "La imagen supera 5 MB.")
    return await forward(request, _up(request, "ocr"))


# ---------------- Catálogo ----------------
@protected.get(
    "/cards",
    tags=["cartas"],
    summary="Búsqueda de cartas por texto",
    description="Indique al menos `name` o `set`.",
    responses={200: {"model": Page[CardSummary]}, **errors(400, 502, *COMMON)},
)
async def search_cards(
    request: Request,
    name: str | None = Query(default=None, min_length=2, max_length=50, examples=["charizard"]),
    set: str | None = Query(default=None, description="Id de expansión", examples=["base1"]),
    number: str | None = Query(default=None, description="Número de colección", examples=["4/102"]),
    hp: int | None = Query(default=None, ge=10, le=500, description="Puntos de vida (PS) exactos; solo con `name`"),
    lang: Lang = "es",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
):
    return await forward(request, _up(request, "catalog"))


@protected.get(
    "/cards/{card_id}/prices",
    tags=["precios"],
    summary="Precios de una carta (TCGplayer USD y Cardmarket EUR)",
    description="`stale: true` indica que los datos vienen del respaldo porque TCGdex no respondió.",
    responses={200: {"model": CardPrices}, **errors(400, 404, 502, *COMMON)},
)
async def card_prices(
    request: Request,
    card_id: str = Path(pattern=ID_PATTERN, examples=["base1-4"]),
    market: Literal["tcgplayer", "cardmarket"] | None = None,
):
    return await forward(request, _up(request, "prices"))


@protected.get(
    "/cards/{card_id}",
    tags=["cartas"],
    summary="Detalle de una carta",
    responses={200: {"model": CardDetail}, **errors(400, 404, 502, *COMMON)},
)
async def get_card(request: Request, card_id: str = Path(pattern=ID_PATTERN, examples=["base1-4"]), lang: Lang = "es"):
    return await forward(request, _up(request, "catalog"))


@protected.get(
    "/sets",
    tags=["expansiones"],
    summary="Lista de expansiones",
    responses={200: {"model": Page[SetSummary]}, **errors(400, 502, *COMMON)},
)
async def list_sets(
    request: Request,
    lang: Lang = "es",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
):
    return await forward(request, _up(request, "catalog"))


@protected.get(
    "/sets/{set_id}",
    tags=["expansiones"],
    summary="Detalle de una expansión",
    responses={200: {"model": SetDetail}, **errors(400, 404, 502, *COMMON)},
)
async def get_set(request: Request, set_id: str = Path(pattern=ID_PATTERN, examples=["base1"]), lang: Lang = "es"):
    return await forward(request, _up(request, "catalog"))


@protected.get(
    "/sets/{set_id}/cards",
    tags=["expansiones"],
    summary="Cartas de una expansión",
    responses={200: {"model": Page[CardSummary]}, **errors(400, 404, 502, *COMMON)},
)
async def set_cards(
    request: Request,
    set_id: str = Path(pattern=ID_PATTERN, examples=["base1"]),
    lang: Lang = "es",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
):
    return await forward(request, _up(request, "catalog"))
