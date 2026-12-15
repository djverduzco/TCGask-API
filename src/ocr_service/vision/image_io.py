"""Validación del archivo: tipo real (firma de bytes) y tamaño."""

import cv2
import numpy as np

from tcgask_common.errors import ApiError

MAX_SIDE = 2000  # px


def detect_format(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def validate_image(data: bytes, max_bytes: int) -> str:
    if not data:
        raise ApiError(400, "invalid_image", "No se recibió ninguna imagen en el campo image.")
    if len(data) > max_bytes:
        raise ApiError(413, "image_too_large", f"La imagen supera {max_bytes // (1024 * 1024)} MB.")
    fmt = detect_format(data)
    if fmt is None:
        raise ApiError(400, "invalid_image", "Formato no permitido. Use JPEG, PNG o WebP.")
    return fmt


def decode_image(data: bytes) -> np.ndarray:
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ApiError(400, "invalid_image", "No se pudo leer la imagen.")
    # Las fotos de celular originales (4000 px o más) no mejoran la lectura y la hacen lenta.
    longest = max(image.shape[:2])
    if longest > MAX_SIDE:
        scale = MAX_SIDE / longest
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return image
