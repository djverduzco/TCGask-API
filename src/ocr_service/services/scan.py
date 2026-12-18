"""Flujo de escaneo: validar imagen -> OCR -> catálogo -> precios.

La confianza final combina dos evidencias independientes: la confianza del OCR en
el nombre y la verificación con la carta encontrada en el catálogo.

    confianza = 1 - (1 - ocr) x (1 - verificación)

Verificación: 0.90 si coincide el número leído; si no, 0.85 si coinciden el nombre
exacto y los PS, 0.75 si solo el nombre exacto, 0.60 si coinciden los PS con un
nombre parcial y 0.40 si solo el nombre en parte. Así, un nombre leído con poca
confianza (fotos borrosas) pero que existe tal cual en el catálogo pasa el umbral,
y una lectura parcial necesita un OCR más seguro.

Los PS (puntos de vida) también sirven para elegir la versión de la carta cuando el
número no se puede leer: 'Torterra' con 340 PS es la Torterra ex, no otra Torterra.
"""

import logging
import time

from starlette.concurrency import run_in_threadpool

from tcgask_common.errors import ApiError

from ..clients.internal import InternalClient
from ..config import Settings
from ..vision.image_io import decode_image, validate_image
from ..vision.reader import CardReader, Recognition

logger = logging.getLogger("ocr")

VERIFIED = 0.90
NAME_EXACT_HP = 0.85
NAME_EXACT = 0.75
NAME_HP = 0.60
NAME_ONLY = 0.40


def local_number(number: str | None) -> str | None:
    """'095/132' -> '95'; 'TG05/TG30' -> 'TG05'."""
    if not number:
        return None
    local = number.split("/")[0].strip().upper()
    return (local.lstrip("0") or "0") if local.isdigit() else local


def final_confidence(
    ocr_confidence: float, number_verified: bool, name_exact: bool = False, hp_verified: bool = False
) -> float:
    if number_verified:
        match = VERIFIED
    elif name_exact:
        match = NAME_EXACT_HP if hp_verified else NAME_EXACT
    else:
        match = NAME_HP if hp_verified else NAME_ONLY
    return round(min(0.99, 1 - (1 - ocr_confidence) * (1 - match)), 2)


class ScanService:
    def __init__(self, reader: CardReader, client: InternalClient, settings: Settings) -> None:
        self.reader = reader
        self.client = client
        self.settings = settings

    async def recognize(self, data: bytes) -> list[Recognition]:
        """Lecturas posibles de la foto, de la más a la menos confiable."""
        validate_image(data, self.settings.max_image_bytes)
        image = decode_image(data)
        # OpenCV y Tesseract son CPU-bound: se ejecutan fuera del event loop.
        read_all = getattr(self.reader, "read_candidates", None)
        if read_all is not None:
            return await run_in_threadpool(read_all, image)
        return [await run_in_threadpool(self.reader.read, image)]

    async def _find_card(self, rec: Recognition, lang: str, headers: dict) -> tuple[dict | None, bool, bool]:
        """Prueba con el nombre completo y, si no hay resultados, quitando palabras del
        final (el OCR a veces agrega ruido: 'Dialga Fo')."""
        words = rec.name.split()
        for size in range(len(words), 0, -1):
            name = " ".join(words[:size])
            if len(name) < 3:
                break
            found = await self._find_by_name(name, rec.number, lang, headers, rec.hp)
            if found[0] is not None:
                return found
        return None, False, False

    async def _find_by_name(
        self, name: str, number: str | None, lang: str, headers: dict, hp: int | None = None
    ) -> tuple[dict | None, bool, bool]:
        """Devuelve (carta, número_verificado, ps_verificados)."""
        langs = [lang] + [other for other in ("es", "en") if other != lang]
        # 1) Nombre + número en todos los idiomas: identifica la versión exacta de la carta
        #    (p. ej. una expansión reciente que aún no existe en español).
        if number:
            for current in langs:
                results = await self.client.search_cards(name, number, current, headers)
                if results:
                    card = await self.client.get_card(results[0]["id"], current, headers)
                    return card, True, bool(hp and card and card.get("hp") == hp)
        # 2) Nombre + PS: sin número, los PS distinguen versiones de la misma carta.
        # 3) Solo el nombre: se toma la primera coincidencia (puede ser otra versión).
        wanted = local_number(number)
        for with_hp in ([hp, None] if hp else [None]):
            for current in langs:
                results = await self.client.search_cards(name, None, current, headers, hp=with_hp)
                if results:
                    chosen = next((r for r in results if wanted and local_number(r.get("number")) == wanted), results[0])
                    verified = wanted is not None and local_number(chosen.get("number")) == wanted
                    card = await self.client.get_card(chosen["id"], current, headers)
                    return card, verified, bool(hp and card and card.get("hp") == hp)
        return None, False, False

    async def scan(self, data: bytes, lang: str, headers: dict) -> dict:
        t0 = time.perf_counter()
        candidates = [r for r in await self.recognize(data) if r.name]
        t_ocr = time.perf_counter()
        usable = [r for r in candidates if r.confidence >= self.settings.min_ocr_confidence]
        if not usable:
            best = candidates[0] if candidates else None
            seen = f" (leído: «{best.name}», confianza OCR {best.confidence:.2f})" if best else ""
            raise ApiError(
                422, "low_confidence", f"No se pudo leer el nombre de la carta{seen}. Envíe otra fotografía."
            )

        # Si hay varias lecturas posibles, el catálogo decide: se prueba cada una y se
        # queda la de mayor confianza final (se detiene en la primera que pasa el umbral).
        best_match: tuple[float, dict, bool, bool, bool, Recognition] | None = None
        for candidate in usable:
            found, verified, hp_verified = await self._find_card(candidate, lang, headers)
            if found is None:
                continue
            exact = (found.get("name") or "").strip().lower() == candidate.name.strip().lower()
            score = final_confidence(candidate.confidence, verified, exact, hp_verified)
            if best_match is None or score > best_match[0]:
                best_match = (score, found, verified, exact, hp_verified, candidate)
            if score >= self.settings.confidence_threshold:
                break
        t_catalog = time.perf_counter()
        if best_match is None:
            raise ApiError(404, "card_not_found", f"No se encontró una carta con el nombre «{usable[0].name}».")
        confidence, card, verified, name_exact, hp_verified, rec = best_match
        if confidence < self.settings.confidence_threshold:
            raise ApiError(
                422,
                "low_confidence",
                f"No se pudo identificar la carta (leído: «{rec.name}», carta: {card.get('id')}, "
                f"confianza {confidence:.2f} < {self.settings.confidence_threshold:.2f}). Envíe otra fotografía.",
            )

        prices = await self.client.get_prices(card["id"], headers)
        t_prices = time.perf_counter()
        timings = {
            "ocr_ms": round((t_ocr - t0) * 1000),
            "catalog_ms": round((t_catalog - t_ocr) * 1000),
            "prices_ms": round((t_prices - t_catalog) * 1000),
        }
        logger.info("Escaneo %s: %s", card["id"], timings)
        notice = None
        if prices is None or not prices.get("markets"):
            prices, notice = None, "No hay precios disponibles para esta carta."
        return {
            "card": card,
            "prices": prices,
            "recognition": {
                "confidence": confidence,
                "ocr_confidence": rec.confidence,
                "number_verified": verified,
                "name_exact": name_exact,
                "hp_verified": hp_verified,
                "method": "ocr",
                "detected_name": rec.name,
                "detected_number": rec.number,
                "detected_hp": rec.hp,
                "card_detected": rec.card_detected,
            },
            "notice": notice,
            "timings": timings,
        }
