import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from catalog_service.config import Settings
from catalog_service.main import create_app
from tests.fixtures.tcgdex_data import CARD_BASE1_4, SEARCH_CHARIZARD, SET_BASE1, SETS

T = "https://tcgdex.test/v2"


@pytest.fixture
def client():
    settings = Settings(tcgdex_base_url=T, redis_url="memory://", tcgdex_retries=0)
    with TestClient(create_app(settings)) as c:
        yield c


@respx.mock
def test_search_by_name_paginates(client):
    respx.get(f"{T}/es/cards", params={"name": "charizard"}).mock(return_value=httpx.Response(200, json=SEARCH_CHARIZARD))
    resp = client.get("/api/v1/cards", params={"name": "charizard", "limit": 2})
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 3 and body["limit"] == 2 and len(body["results"]) == 2
    assert body["results"][0] == {
        "id": "base1-4",
        "name": "Charizard",
        "set_id": "base1",
        "set": None,
        "number": "4",
        "image": "https://assets.tcgdex.net/en/base/base1/4",
    }


@respx.mock
def test_search_by_name_and_number(client):
    respx.get(f"{T}/en/cards").mock(return_value=httpx.Response(200, json=SEARCH_CHARIZARD))
    body = client.get("/api/v1/cards", params={"name": "charizard", "number": "006/197", "lang": "en"}).json()
    assert [c["id"] for c in body["results"]] == ["sv03.5-006"]


@respx.mock
def test_search_by_name_and_hp_uses_tcgdex_exact_filter(client):
    route = respx.get(f"{T}/es/cards", params={"name": "charizard", "hp": "eq:120"}).mock(
        return_value=httpx.Response(200, json=SEARCH_CHARIZARD[:1])
    )
    body = client.get("/api/v1/cards", params={"name": "charizard", "hp": 120}).json()
    assert route.called
    assert body["total"] == 1


def test_search_rejects_invalid_hp(client):
    assert client.get("/api/v1/cards", params={"name": "charizard", "hp": 5}).status_code in (400, 422)


@respx.mock
def test_search_by_set(client):
    respx.get(f"{T}/es/sets/base1").mock(return_value=httpx.Response(200, json=SET_BASE1))
    body = client.get("/api/v1/cards", params={"set": "base1", "name": "char"}).json()
    assert body["total"] == 1
    assert body["results"][0]["set"] == "Base Set"


def test_search_requires_a_filter(client):
    resp = client.get("/api/v1/cards")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_request"


def test_invalid_limit_is_400(client):
    assert client.get("/api/v1/cards", params={"name": "pika", "limit": 500}).status_code == 400


@respx.mock
def test_card_detail(client):
    respx.get(f"{T}/es/cards/base1-4").mock(return_value=httpx.Response(200, json=CARD_BASE1_4))
    body = client.get("/api/v1/cards/base1-4").json()
    assert body["number"] == "4/102"
    assert body["hp"] == 120
    assert body["stale"] is False


@respx.mock
def test_card_not_found(client):
    respx.get(f"{T}/es/cards/nope-1").mock(return_value=httpx.Response(404))
    resp = client.get("/api/v1/cards/nope-1")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "card_not_found"


@respx.mock
def test_card_detail_uses_backup_when_tcgdex_fails(client):
    route = respx.get(f"{T}/es/cards/base1-4")
    route.mock(return_value=httpx.Response(200, json=CARD_BASE1_4))
    assert client.get("/api/v1/cards/base1-4").json()["stale"] is False

    client.portal.call(client.app.state.cache.delete, "catalog:es:card:base1-4:fresh")
    route.mock(return_value=httpx.Response(503))
    body = client.get("/api/v1/cards/base1-4").json()
    assert body["stale"] is True and body["name"] == "Charizard"


@respx.mock
def test_upstream_error_without_backup_is_502(client):
    respx.get(f"{T}/es/cards/base1-9").mock(return_value=httpx.Response(500))
    resp = client.get("/api/v1/cards/base1-9")
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "upstream_error"


@respx.mock
def test_sets(client):
    respx.get(f"{T}/es/sets").mock(return_value=httpx.Response(200, json=SETS))
    respx.get(f"{T}/es/sets/base1").mock(return_value=httpx.Response(200, json=SET_BASE1))
    sets = client.get("/api/v1/sets", params={"limit": 2}).json()
    assert sets["total"] == 3 and sets["results"][1]["name"] == "Jungle"

    detail = client.get("/api/v1/sets/base1").json()
    assert detail["serie"] == "Base" and detail["release_date"] == "1999-01-09"

    cards = client.get("/api/v1/sets/base1/cards").json()
    assert cards["total"] == 3


@respx.mock
def test_catalog_is_cached(client):
    route = respx.get(f"{T}/es/sets").mock(return_value=httpx.Response(200, json=SETS))
    client.get("/api/v1/sets")
    client.get("/api/v1/sets")
    assert route.call_count == 1


@respx.mock
def test_missing_spanish_texts_are_filled_from_english(client):
    es = {**CARD_BASE1_4, "attacks": [{"cost": ["Fire"], "name": None, "damage": 100}]}
    respx.get(f"{T}/es/cards/base1-4").mock(return_value=httpx.Response(200, json=es))
    respx.get(f"{T}/en/cards/base1-4").mock(return_value=httpx.Response(200, json=CARD_BASE1_4))
    body = client.get("/api/v1/cards/base1-4").json()
    assert body["attacks"][0]["name"] == "Fire Spin"
    assert body["attacks"][0]["damage"] == "100"
