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
from ..vision.back import looks_like_back
from ..vision.image_io import decode_image, validate_image
from ..vision.reader import CardReader, Recognition
from ..vision.species import snap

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


def set_total(number: str | None) -> int | None:
    """'090/162' -> 162 (cartas de la expansión). Sirve aunque el número local se lea mal."""
    if not number or "/" not in number:
        return None
    total = number.split("/")[1].strip()
    return int(total) if total.isdigit() and int(total) >= 10 else None


def same_card(name: str, results: list[dict]) -> list[dict]:
    """Solo resultados que contienen la palabra leída completa.

    TCGdex busca por subcadena: 'era' (ruido del OCR) encuentra 'Gerania' y la
    confianza del OCR bastaba para aceptarla. 'Torterra' sí vale para 'Torterra ex'."""
    word = name.split()[0].lower()
    return [r for r in results if not r.get("name") or word in r["name"].lower().split()]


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
            candidates = await run_in_threadpool(read_all, image)
        else:
            candidates = [await run_in_threadpool(self.reader.read, image)]
        # Si no se leyó el nombre de ningún Pokémon, puede ser el reverso de la carta:
        # se avisa en lugar de buscar texto suelto ('ADA') en el catálogo.
        # Solo sin nombre ni número: una carta de frente con fondo azul no es un reverso.
        if not any(r.name and snap(r.name.split()[0])[1] == 1.0 for r in candidates) and not any(
            r.number for r in candidates
        ):
            if await run_in_threadpool(looks_like_back, image):
                raise ApiError(
                    422, "card_back", "La foto muestra el reverso de la carta. Fotografíe el frente, donde está el nombre."
                )
        return candidates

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
                results = same_card(name, await self.client.search_cards(name, number, current, headers))
                if results:
                    card = await self.client.get_card(results[0]["id"], current, headers)
                    return card, True, bool(hp and card and card.get("hp") == hp)
        # 2) Nombre + PS: sin número, los PS distinguen versiones de la misma carta.
        # 3) Solo el nombre: se toma la primera coincidencia (puede ser otra versión).
        wanted = local_number(number)
        for with_hp in ([hp, None] if hp else [None]):
            for current in langs:
                results = same_card(name, await self.client.search_cards(name, None, current, headers, hp=with_hp))
                if results:
                    chosen = next((r for r in results if wanted and local_number(r.get("number")) == wanted), None)
                    if chosen is None:
                        chosen = await self._by_set_total(results, set_total(number), current, headers) or results[0]
                    verified = wanted is not None and local_number(chosen.get("number")) == wanted
                    card = await self.client.get_card(chosen["id"], current, headers)
                    return card, verified, bool(hp and card and card.get("hp") == hp)
        return None, False, False

    async def _by_set_total(
        self, results: list[dict], total: int | None, lang: str, headers: dict
    ) -> dict | None:
        """Entre varias versiones, la de la expansión con ese total de cartas ('/162').

        Cuando el número local es ilegible ('4/167' en vez de '024/167') el total suele
        leerse bien y distingue la expansión."""
        if not total or len(results) < 2:
            return None
        counts: dict[str, tuple[int | None, int | None]] = {}
        for result in results[:10]:
            set_id = result.get("set_id")
            if not set_id or set_id in counts:
                continue
            info = await self.client.get_set(set_id, lang, headers) or {}
            counts[set_id] = (info.get("official_count"), info.get("card_count"))
        return next((r for r in results if total in counts.get(r.get("set_id"), ())), None)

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
