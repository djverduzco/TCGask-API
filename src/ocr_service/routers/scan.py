from typing import Literal

from fastapi import APIRouter, File, Form, Request, UploadFile

from tcgask_common.app_factory import CLIENT_ID_HEADER, REQUEST_ID_HEADER
from tcgask_common.errors import ApiError

from ..schemas.scan import ScanResponse

router = APIRouter(prefix="/api/v1/cards", tags=["escaneo"])


@router.post("/scan", response_model=ScanResponse, response_model_exclude_none=True)
async def scan_card(
    request: Request,
    image: UploadFile = File(description="Foto de la carta (JPEG, PNG o WebP, máx. 5 MB)"),
    lang: Literal["es", "en"] = Form(default="es"),
):
    """Identifica una carta por foto y devuelve sus datos y precios."""
    settings = request.app.state.settings
    # Se lee 1 byte extra para detectar archivos de más de 5 MB sin cargarlos completos.
    data = await image.read(settings.max_image_bytes + 1)
    if len(data) > settings.max_image_bytes:
        raise ApiError(413, "image_too_large", "La imagen supera 5 MB.")
    headers = {
        REQUEST_ID_HEADER: request.state.request_id,
        CLIENT_ID_HEADER: request.headers.get(CLIENT_ID_HEADER, ""),
    }
    return await request.app.state.scan.scan(data, lang, headers)
