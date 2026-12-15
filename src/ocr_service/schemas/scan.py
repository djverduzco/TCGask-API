from typing import Any

from pydantic import BaseModel


class RecognitionInfo(BaseModel):
    confidence: float
    ocr_confidence: float
    number_verified: bool
    name_exact: bool
    method: str = "ocr"
    detected_name: str | None
    detected_number: str | None
    card_detected: bool


class ScanResponse(BaseModel):
    card: dict[str, Any]
    prices: dict[str, Any] | None
    recognition: RecognitionInfo
    notice: str | None = None
    timings: dict[str, int] | None = None  # milisegundos por etapa: ocr, catálogo, precios
