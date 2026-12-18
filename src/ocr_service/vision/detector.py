"""Detección de la carta con OpenCV: contorno, perspectiva y recorte."""

import cv2
import numpy as np

# Proporción estándar de una carta Pokémon: 63 x 88 mm.
CARD_W, CARD_H = 630, 880


def _order_corners(pts: np.ndarray) -> np.ndarray:
    pts = pts.reshape(4, 2).astype("float32")
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array(
        [pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]],
        dtype="float32",
    )


def _quad_from_contour(contour: np.ndarray) -> np.ndarray:
    """Obtiene las 4 esquinas de la carta.

    Se parte del rectángulo mínimo que la envuelve y, para cada esquina, se toma el
    punto del contorno más cercano. Así se tolera la perspectiva de la foto y las
    esquinas redondeadas o los adornos del borde (como la etiqueta 'Básico').
    """
    hull = cv2.convexHull(contour).reshape(-1, 2).astype(np.float32)
    box = cv2.boxPoints(cv2.minAreaRect(hull))
    corners = [hull[np.argmin(np.linalg.norm(hull - corner, axis=1))] for corner in box]
    return np.array(corners, dtype=np.float32)


def _looks_like_card(quad: np.ndarray) -> bool:
    """Proporción de carta (63/88 = 0.716) con margen amplio por la perspectiva:
    una carta fotografiada en ángulo se ve más alargada o más cuadrada."""
    if not cv2.isContourConvex(_order_corners(quad).reshape(-1, 1, 2)):
        return False
    (_, _), (w, h), _ = cv2.minAreaRect(quad.astype(np.float32))
    if min(w, h) == 0:
        return False
    ratio = min(w, h) / max(w, h)
    return 0.4 <= ratio <= 1.0


def find_card_contour(image: np.ndarray) -> np.ndarray | None:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    min_area = 0.05 * image.shape[0] * image.shape[1]
    kernel = np.ones((7, 7), np.uint8)
    best: tuple[float, np.ndarray] | None = None
    # Varios umbrales, porque una carta clara sobre fondo claro tiene bordes débiles.
    # Se queda el cuadrilátero con forma de carta más grande (no el primero), para no
    # confundir la carta con el marco interior de la ilustración.
    for low, high in ((50, 150), (30, 100), (15, 60)):
        edges = cv2.morphologyEx(cv2.Canny(blurred, low, high), cv2.MORPH_CLOSE, kernel, iterations=2)
        contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:3]:
            hull_area = cv2.contourArea(cv2.convexHull(contour))
            if hull_area < min_area:
                break
            quad = _quad_from_contour(contour)
            if _looks_like_card(quad) and (best is None or hull_area > best[0]):
                best = (hull_area, quad)
    return None if best is None else best[1]


def _warp(image: np.ndarray, corners: np.ndarray) -> np.ndarray:
    dst = np.array([[0, 0], [CARD_W - 1, 0], [CARD_W - 1, CARD_H - 1], [0, CARD_H - 1]], dtype="float32")
    matrix = cv2.getPerspectiveTransform(corners.astype("float32"), dst)
    return cv2.warpPerspective(image, matrix, (CARD_W, CARD_H))


def _suspicious(quad: np.ndarray, shape: tuple[int, ...]) -> bool:
    """El contorno probablemente se mezcló con otra cosa (mano, mesa, teclado):
    toca el borde de la foto o sus lados opuestos miden muy distinto."""
    h, w = shape[:2]
    touches = any(x <= 2 or y <= 2 or x >= w - 3 or y >= h - 3 for x, y in quad)
    side = [np.linalg.norm(quad[i] - quad[(i + 1) % 4]) for i in range(4)]
    uneven = min(side[0], side[2]) / max(side[0], side[2], 1) < 0.8 or min(side[1], side[3]) / max(
        side[1], side[3], 1
    ) < 0.8
    return touches or uneven


def _from_top_edge(ordered: np.ndarray, k: int) -> np.ndarray:
    """Reconstruye la carta a partir de un solo lado (el que queda arriba) y la
    proporción 63x88. Sirve cuando una mano o un objeto tapa la parte de abajo."""
    corners = np.roll(ordered, -k, axis=0)
    p0, p1 = corners[0], corners[1]
    v = p1 - p0
    normal = np.array([-v[1], v[0]], dtype=np.float32)
    center = ordered.mean(axis=0)
    if np.dot(center - p0, normal) < 0:  # la normal debe apuntar hacia dentro de la carta
        normal = -normal
    normal /= np.linalg.norm(normal) or 1
    height = np.linalg.norm(v) * CARD_H / CARD_W
    return np.array([p0, p1, p1 + normal * height, p0 + normal * height], dtype=np.float32)


def card_candidates(image: np.ndarray) -> list[tuple[np.ndarray, bool]]:
    """Versiones enderezadas de la carta en sus 4 orientaciones posibles.

    La carta puede estar al revés o de lado, así que se generan las 4 rotaciones
    (primero las que dejan arriba un lado corto). Si no se detecta el contorno,
    se usa la imagen completa en vertical y al revés.
    """
    quad = find_card_contour(image)
    if quad is not None:
        ordered = _order_corners(quad)  # tl, tr, br, bl
        top = np.linalg.norm(ordered[0] - ordered[1])
        side = np.linalg.norm(ordered[0] - ordered[3])
        shifts = (0, 2, 1, 3) if top <= side else (1, 3, 0, 2)
        detected = [(_warp(image, np.roll(ordered, -k, axis=0)), True) for k in shifts]
        if _suspicious(ordered, image.shape):
            rebuilt = [(_warp(image, _from_top_edge(ordered, k)), True) for k in (0, 2, 1, 3)]
            detected = rebuilt + detected
    else:
        detected = []
    # Respaldo: la imagen completa (sirve si la foto ya es solo la carta).
    portrait = image if image.shape[0] >= image.shape[1] else cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
    whole = cv2.resize(portrait, (CARD_W, CARD_H))
    return detected + [(whole, False), (cv2.rotate(whole, cv2.ROTATE_180), False)]


def extract_card(image: np.ndarray) -> tuple[np.ndarray, bool]:
    """Devuelve la carta enderezada a 630x880 (primera orientación) y si se detectó."""
    return card_candidates(image)[0]


# Ventanas (y0, y1, x0, x1) en fracciones de la carta. Se prueban varias porque la
# etiqueta 'Básico'/'Fase 1' cambia de ancho y la foto puede quedar algo desplazada.
NAME_WINDOWS = (
    (0.015, 0.085, 0.17, 0.72),
    (0.02, 0.10, 0.0, 0.75),
    (0.02, 0.09, 0.12, 0.72),
    (0.01, 0.11, 0.10, 0.85),
)
NUMBER_WINDOW = (0.86, 0.99, 0.0, 1.0)
NUMBER_CORNER = (0.92, 0.99, 0.0, 0.5)  # esquina inferior izquierda (cartas recientes)
HP_WINDOW = (0.01, 0.10, 0.55, 0.97)  # esquina superior derecha: 'PS 120' + símbolo de tipo


def _crop(card: np.ndarray, window: tuple[float, float, float, float]) -> np.ndarray:
    h, w = card.shape[:2]
    y0, y1, x0, x1 = window
    return card[int(y0 * h) : int(y1 * h), int(x0 * w) : int(x1 * w)]


def name_regions(card: np.ndarray) -> list[np.ndarray]:
    return [_crop(card, win) for win in NAME_WINDOWS]


def hp_region(card: np.ndarray) -> np.ndarray:
    return _crop(card, HP_WINDOW)


def number_regions(card: np.ndarray) -> list[np.ndarray]:
    return [_crop(card, NUMBER_WINDOW), _crop(card, NUMBER_CORNER)]


def crop_regions(card: np.ndarray) -> dict[str, np.ndarray]:
    """Zonas de la carta donde están el nombre (arriba) y el número (abajo)."""
    return {"name": _crop(card, NAME_WINDOWS[0]), "number": _crop(card, NUMBER_WINDOW)}


def preprocess_variants(region: np.ndarray) -> list[np.ndarray]:
    """Versiones de la región para OCR: escala de grises, Otsu y umbral adaptativo."""
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    scale = max(1.0, 1200 / max(gray.shape[1], 1))  # texto pequeño: se amplía
    gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gray = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    _, otsu = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    adaptive = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10)
    return [gray, otsu, adaptive]
