import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from prices_service.config import Settings
from prices_service.main import create_app
from prices_service.services.prices import map_pricing
from tests.fixtures.tcgdex_data import CARD_BASE1_4

T = "https://tcgdex.test/v2"


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        tcgdex_base_url=T,
        redis_url="memory://",
        tcgdex_retries=0,
        database_url=f"sqlite+aiosqlite:///{tmp_path}/prices.db",
    )
    app = create_app(settings)
    with TestClient(app) as c:
        from tcgask_common.db import create_all

        c.portal.call(create_all, c.app.state.prices.sessions.kw["bind"])
        yield c


def test_map_pricing():
    markets = map_pricing(CARD_BASE1_4["pricing"])
    by_key = {(m["market"], m["variant"]): m for m in markets}
    assert by_key[("tcgplayer", "holofoil")]["market_price"] == 410.5
    assert by_key[("tcgplayer", "holofoil")]["currency"] == "USD"
    assert by_key[("cardmarket", "normal")]["trend"] == 380.25
    assert by_key[("cardmarket", "holo")]["avg"] == 500.0
    assert map_pricing(None) == []


@respx.mock
def test_get_prices_and_filter_by_market(client):
    respx.get(f"{T}/en/cards/base1-4").mock(return_value=httpx.Response(200, json=CARD_BASE1_4))
    body = client.get("/api/v1/cards/base1-4/prices").json()
    assert body["source"] == "TCGdex" and body["stale"] is False
    assert {m["market"] for m in body["markets"]} == {"tcgplayer", "cardmarket"}

    only_cm = client.get("/api/v1/cards/base1-4/prices", params={"market": "cardmarket"}).json()
    assert {m["market"] for m in only_cm["markets"]} == {"cardmarket"}


@respx.mock
def test_prices_are_saved_in_history(client):
    respx.get(f"{T}/en/cards/base1-4").mock(return_value=httpx.Response(200, json=CARD_BASE1_4))
    client.get("/api/v1/cards/base1-4/prices")

    async def count():
        from sqlalchemy import func, select

        from tcgask_common.models import Card, Price

        async with client.app.state.prices.sessions() as s:
            cards = (await s.execute(select(func.count()).select_from(Card))).scalar_one()
            prices = (await s.execute(select(func.count()).select_from(Price))).scalar_one()
            return cards, prices

    assert client.portal.call(count) == (1, 3)


@respx.mock
def test_card_without_prices(client):
    card = {**CARD_BASE1_4, "pricing": None}
    respx.get(f"{T}/en/cards/base1-4").mock(return_value=httpx.Response(200, json=card))
    body = client.get("/api/v1/cards/base1-4/prices").json()
    assert body["markets"] == [] and "notice" in body


@respx.mock
def test_timeout_without_backup_is_504(client):
    respx.get(f"{T}/en/cards/base1-4").mock(side_effect=httpx.ReadTimeout("lento"))
    resp = client.get("/api/v1/cards/base1-4/prices")
    assert resp.status_code == 504
    assert resp.json()["error"]["code"] == "upstream_timeout"


def test_invalid_market(client):
    assert client.get("/api/v1/cards/base1-4/prices", params={"market": "ebay"}).status_code == 400
