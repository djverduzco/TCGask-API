"""Llamadas a los servicios de catálogo y precios dentro de la red privada."""

import httpx

from tcgask_common.errors import ApiError


class InternalClient:
    def __init__(self, http: httpx.AsyncClient, catalog_url: str, prices_url: str, timeout: float) -> None:
        self.http = http
        self.catalog_url = catalog_url.rstrip("/")
        self.prices_url = prices_url.rstrip("/")
        self.timeout = timeout

    async def _get(self, url: str, params: dict, headers: dict) -> httpx.Response:
        try:
            return await self.http.get(url, params=params, headers=headers, timeout=self.timeout)
        except httpx.TimeoutException as exc:
            raise ApiError(504, "upstream_timeout", "Un servicio interno no respondió a tiempo.") from exc
        except httpx.HTTPError as exc:
            raise ApiError(503, "service_unavailable", "Un servicio interno no está disponible.") from exc

    async def search_cards(
        self, name: str, number: str | None, lang: str, headers: dict, hp: int | None = None
    ) -> list[dict]:
        params = {"name": name[:50], "lang": lang, "limit": 10}
        if number:
            params["number"] = number
        if hp:
            params["hp"] = hp
        resp = await self._get(f"{self.catalog_url}/api/v1/cards", params, headers)
        if resp.status_code == 504:
            raise ApiError(504, "upstream_timeout", "TCGdex no respondió a tiempo.")
        if resp.status_code >= 500:
            raise ApiError(502, "upstream_error", "El catálogo no pudo consultar TCGdex.")
        if resp.status_code >= 400:
            return []
        return resp.json().get("results", [])

    async def get_card(self, card_id: str, lang: str, headers: dict) -> dict | None:
        resp = await self._get(f"{self.catalog_url}/api/v1/cards/{card_id}", {"lang": lang}, headers)
        if resp.status_code == 404:
            return None
        if resp.status_code >= 400:
            raise ApiError(502, "upstream_error", "El catálogo respondió con error.")
        return resp.json()

    async def get_set(self, set_id: str, lang: str, headers: dict) -> dict | None:
        resp = await self._get(f"{self.catalog_url}/api/v1/sets/{set_id}", {"lang": lang}, headers)
        return resp.json() if resp.status_code == 200 else None

    async def get_prices(self, card_id: str, headers: dict) -> dict | None:
        try:
            resp = await self._get(f"{self.prices_url}/api/v1/cards/{card_id}/prices", {}, headers)
        except ApiError:
            return None
        return resp.json() if resp.status_code == 200 else None
