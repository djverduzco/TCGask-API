"""Cliente asíncrono de TCGdex API v2 y funciones para mapear sus respuestas.

Política de la Etapa 3: 5 s por llamada y un reintento.
"""

import asyncio
import logging
from typing import Any

import httpx

from .errors import ApiError

logger = logging.getLogger(__name__)


class TcgdexClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        base_url: str = "https://api.tcgdex.net/v2",
        timeout: float = 5.0,
        retries: int = 1,
    ) -> None:
        self._http = http
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._retries = retries

    async def get(self, lang: str, path: str, params: dict[str, Any] | None = None) -> Any | None:
        """GET a TCGdex. Devuelve None si el recurso no existe (404)."""
        url = f"{self._base_url}/{lang}/{path.lstrip('/')}"
        last_exc: Exception | None = None
        for attempt in range(self._retries + 1):
            try:
                resp = await self._http.get(url, params=params, timeout=self._timeout)
            except httpx.TimeoutException as exc:
                last_exc = exc
                logger.warning("TCGdex timeout (intento %s): %s", attempt + 1, url)
            except httpx.HTTPError as exc:
                last_exc = exc
                logger.warning("TCGdex error de red (intento %s): %s", attempt + 1, exc)
            else:
                if resp.status_code == 404:
                    return None
                if resp.status_code < 500:
                    resp.raise_for_status()
                    return resp.json()
                last_exc = httpx.HTTPStatusError(
                    f"TCGdex respondió {resp.status_code}", request=resp.request, response=resp
                )
            if attempt < self._retries:
                await asyncio.sleep(0.2)

        if isinstance(last_exc, httpx.TimeoutException):
            raise ApiError(504, "upstream_timeout", "TCGdex no respondió a tiempo.")
        raise ApiError(502, "upstream_error", "TCGdex respondió con error.")


def set_id_from_card_id(card_id: str) -> str:
    return card_id.rsplit("-", 1)[0] if "-" in card_id else card_id


def map_card_summary(brief: dict, set_name: str | None = None) -> dict:
    return {
        "id": brief["id"],
        "name": brief.get("name"),
        "set_id": set_id_from_card_id(brief["id"]),
        "set": set_name,
        "number": brief.get("localId"),
        "image": brief.get("image"),
    }


def map_card_detail(card: dict) -> dict:
    """Convierte una carta de TCGdex al esquema de TCGask (snake_case)."""
    card_set = card.get("set") or {}
    official = (card_set.get("cardCount") or {}).get("official")
    local_id = card.get("localId")
    number = f"{local_id}/{official}" if local_id and official else local_id

    def _first(items: list | None) -> dict | None:
        if not items:
            return None
        return {"type": items[0].get("type"), "value": items[0].get("value")}

    return {
        "id": card["id"],
        "name": card.get("name"),
        "set_id": card_set.get("id") or set_id_from_card_id(card["id"]),
        "set": card_set.get("name"),
        "number": number,
        "category": card.get("category"),
        "hp": card.get("hp"),
        "types": card.get("types") or [],
        "rarity": card.get("rarity"),
        "retreat_cost": card.get("retreat"),
        "attacks": [
            {
                "name": a.get("name"),
                "cost": a.get("cost") or [],
                "damage": None if a.get("damage") is None else str(a.get("damage")),
                "effect": a.get("effect"),
            }
            for a in card.get("attacks") or []
        ],
        "weakness": _first(card.get("weaknesses")),
        "resistance": _first(card.get("resistances")),
        "illustrator": card.get("illustrator"),
        "image": card.get("image"),
    }


def fill_missing(primary: dict, fallback: dict) -> dict:
    """Completa los campos vacíos de una carta con otra versión (p. ej. la inglesa).

    TCGdex no tiene traducidos todos los textos de expansiones antiguas: en español
    algunos ataques llegan sin nombre o sin efecto.
    """
    merged = dict(primary)
    for key, value in fallback.items():
        if merged.get(key) in (None, "", []) and value not in (None, "", []):
            merged[key] = value
    attacks, fb_attacks = merged.get("attacks") or [], fallback.get("attacks") or []
    if len(attacks) == len(fb_attacks):
        merged["attacks"] = [
            {k: (a.get(k) if a.get(k) not in (None, "", []) else b.get(k)) for k in {**b, **a}}
            for a, b in zip(attacks, fb_attacks)
        ]
    return merged


def has_missing_text(detail: dict) -> bool:
    if not detail.get("name"):
        return True
    return any(not attack.get("name") for attack in detail.get("attacks") or [])
