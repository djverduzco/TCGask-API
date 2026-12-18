"""Lógica del catálogo: consulta TCGdex con caché de 24 h y respaldo de 7 días."""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from tcgask_common.cache import Cache, cached_with_backup
from tcgask_common.errors import ApiError
from tcgask_common.pagination import paginate
from tcgask_common.tcgdex import TcgdexClient, fill_missing, has_missing_text, map_card_detail, map_card_summary

from ..config import Settings
from ..repositories.cards import save_card_best_effort


def _normalize_number(number: str) -> str:
    """'004/102' -> '4'; 'SV001' -> 'SV001'."""
    local = number.split("/")[0].strip()
    if local.isdigit():
        return local.lstrip("0") or "0"
    return local.upper()


def _map_set(s: dict) -> dict:
    count = s.get("cardCount") or {}
    return {
        "id": s["id"],
        "name": s.get("name") or s["id"],
        "card_count": count.get("total"),
        "official_count": count.get("official"),
        "logo": s.get("logo"),
        "symbol": s.get("symbol"),
    }


class CatalogService:
    def __init__(
        self,
        tcgdex: TcgdexClient,
        cache: Cache,
        settings: Settings,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self.tcgdex = tcgdex
        self.cache = cache
        self.settings = settings
        self.sessions = sessions

    async def _cached(self, key: str, fetch):
        return await cached_with_backup(
            self.cache, key, self.settings.catalog_ttl, self.settings.backup_ttl, fetch
        )

    # ---------- expansiones ----------
    async def _raw_set(self, set_id: str, lang: str) -> dict:
        async def fetch():
            data = await self.tcgdex.get(lang, f"sets/{set_id}")
            if data is None:
                raise ApiError(404, "not_found", f"La expansión {set_id} no existe.")
            return data

        data, stale, _ = await self._cached(f"catalog:{lang}:set:{set_id}", fetch)
        return {**data, "_stale": stale}

    async def list_sets(self, lang: str, page: int, limit: int) -> dict:
        async def fetch():
            return await self.tcgdex.get(lang, "sets") or []

        data, _, _ = await self._cached(f"catalog:{lang}:sets", fetch)
        return paginate([_map_set(s) for s in data], page, limit)

    async def get_set(self, set_id: str, lang: str) -> dict:
        raw = await self._raw_set(set_id, lang)
        serie = raw.get("serie") or {}
        return {
            **_map_set(raw),
            "serie": serie.get("name"),
            "release_date": raw.get("releaseDate"),
            "stale": raw["_stale"],
        }

    async def set_cards(self, set_id: str, lang: str, page: int, limit: int) -> dict:
        raw = await self._raw_set(set_id, lang)
        cards = [map_card_summary(c, raw.get("name")) for c in raw.get("cards") or []]
        return paginate(cards, page, limit)

    # ---------- cartas ----------
    async def search_cards(
        self,
        name: str | None,
        set_id: str | None,
        number: str | None,
        lang: str,
        page: int,
        limit: int,
        hp: int | None = None,
    ) -> dict:
        if not name and not set_id:
            raise ApiError(400, "invalid_request", "Indique al menos name o set para buscar.")

        if set_id:
            raw = await self._raw_set(set_id, lang)
            cards = [map_card_summary(c, raw.get("name")) for c in raw.get("cards") or []]
            if name:
                needle = name.lower()
                cards = [c for c in cards if needle in (c["name"] or "").lower()]
        else:
            params = {"name": name}
            if hp:  # filtro exacto de TCGdex (los resultados no traen los PS)
                params["hp"] = f"eq:{hp}"

            async def fetch():
                return await self.tcgdex.get(lang, "cards", params=params) or []

            suffix = f":hp{hp}" if hp else ""
            data, _, _ = await self._cached(f"catalog:{lang}:search:{name.lower()}{suffix}", fetch)
            cards = [map_card_summary(c) for c in data]

        if number:
            wanted = _normalize_number(number)
            cards = [c for c in cards if _normalize_number(c["number"] or "") == wanted]

        return paginate(cards, page, limit)

    async def get_card(self, card_id: str, lang: str) -> dict:
        async def fetch():
            data = await self.tcgdex.get(lang, f"cards/{card_id}")
            if data is None:
                raise ApiError(404, "card_not_found", f"La carta {card_id} no existe.")
            detail = map_card_detail(data)
            if lang != "en" and has_missing_text(detail):
                # Textos sin traducir en TCGdex: se completan con la versión en inglés.
                english = await self.tcgdex.get("en", f"cards/{card_id}")
                if english:
                    detail = fill_missing(detail, map_card_detail(english))
            return detail

        detail, stale, _ = await self._cached(f"catalog:{lang}:card:{card_id}", fetch)
        if not stale:
            await save_card_best_effort(self.sessions, detail)
        return {**detail, "stale": stale}
