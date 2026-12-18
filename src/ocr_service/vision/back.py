"""Detección del reverso de una carta Pokémon.

El reverso es casi todo azul (remolino) con el logotipo amarillo. Ninguna cara
frontal tiene tanto azul y amarillo a la vez, salvo quizá alguna carta de tipo Agua;
por eso solo se usa cuando el OCR no encontró el nombre de ningún Pokémon.
"""

import cv2
import numpy as np

from .detector import card_candidates

MIN_BLUE = 0.45  # fracción de la carta en azul saturado
MIN_YELLOW = 0.05  # fracción en amarillo (logotipo)


def color_fractions(image: np.ndarray) -> tuple[float, float]:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    h, s, v = cv2.split(hsv)
    blue = ((h >= 95) & (h <= 130) & (s >= 70) & (v >= 50)).mean()
    yellow = ((h >= 18) & (h <= 35) & (s >= 120) & (v >= 150)).mean()
    return float(blue), float(yellow)


def looks_like_back(image: np.ndarray) -> bool:
    card, _ = card_candidates(image)[0]  # la carta enderezada (o la foto completa)
    blue, yellow = color_fractions(card)
    return blue >= MIN_BLUE and yellow >= MIN_YELLOW
