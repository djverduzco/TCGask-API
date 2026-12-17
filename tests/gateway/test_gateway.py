import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from gateway.config import Settings
from gateway.main import create_app

AUTH, CAT, PRI, OCR = "http://auth.test", "http://catalog.test", "http://prices.test", "http://ocr.test"
VALID = {"valida": True, "cliente_id": "cli_abc", "expira_en": "2027-03-14T00:00:00Z"}


@pytest.fixture
def client():
    settings = Settings(auth_url=AUTH, catalog_url=CAT, prices_url=PRI, ocr_url=OCR, redis_url="memory://")
    with TestClient(create_app(settings)) as c:
        yield c


def mock_valid_key():
    return respx.get(f"{AUTH}/internal/validate").mock(return_value=httpx.Response(200, json=VALID))


def test_missing_key_is_401(client):
    resp = client.get("/api/v1/cards", params={"name": "pikachu"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"
    assert "X-Request-ID" in resp.headers


@respx.mock
def test_invalid_key_is_401(client):
    respx.get(f"{AUTH}/internal/validate").mock(
        return_value=httpx.Response(401, json={"error": {"code": "unauthorized", "message": "x"}})
    )
    assert client.get("/api/v1/sets", headers={"X-API-Key": "tcg_mala"}).status_code == 401


@respx.mock
def test_forwards_with_client_id_and_without_api_key(client):
    mock_valid_key()
    route = respx.get(f"{CAT}/api/v1/cards").mock(
        return_value=httpx.Response(200, json={"page": 1, "limit": 20, "total": 0, "results": []})
    )
    resp = client.get("/api/v1/cards", params={"name": "pikachu"}, headers={"X-API-Key": "tcg_ok"})
    assert resp.status_code == 200
    sent = route.calls.last.request
    assert sent.headers["X-Cliente-ID"] == "cli_abc"
    assert "X-API-Key" not in sent.headers
    assert sent.url.params["name"] == "pikachu"
    assert resp.headers["X-RateLimit-Remaining"] == "59"


@respx.mock
def test_routes_to_the_right_service(client):
    mock_valid_key()
    prices = respx.get(f"{PRI}/api/v1/cards/base1-4/prices").mock(return_value=httpx.Response(200, json={}))
    card = respx.get(f"{CAT}/api/v1/cards/base1-4").mock(return_value=httpx.Response(200, json={}))
    scan = respx.post(f"{OCR}/api/v1/cards/scan").mock(return_value=httpx.Response(200, json={}))
    keys = respx.delete(f"{AUTH}/api/v1/api-keys/key_1").mock(return_value=httpx.Response(204))
    h = {"X-API-Key": "tcg_ok"}

    client.get("/api/v1/cards/base1-4/prices", headers=h)
    client.get("/api/v1/cards/base1-4", headers=h)
    client.post("/api/v1/cards/scan", headers=h, files={"image": ("c.png", b"\x89PNG", "image/png")})
    assert client.delete("/api/v1/api-keys/key_1", headers=h).status_code == 204
    assert prices.called and card.called and scan.called and keys.called


@respx.mock
def test_validation_is_cached(client):
    validate = mock_valid_key()
    respx.get(f"{CAT}/api/v1/sets").mock(return_value=httpx.Response(200, json={}))
    for _ in range(3):
        client.get("/api/v1/sets", headers={"X-API-Key": "tcg_ok"})
    assert validate.call_count == 1


@respx.mock
def test_rate_limit_429_after_60_requests(client):
    mock_valid_key()
    respx.get(f"{CAT}/api/v1/sets").mock(return_value=httpx.Response(200, json={}))
    h = {"X-API-Key": "tcg_ok"}
    statuses = [client.get("/api/v1/sets", headers=h).status_code for _ in range(61)]
    assert statuses[:60] == [200] * 60
    last = client.get("/api/v1/sets", headers=h)
    assert last.status_code == 429
    assert last.json()["error"]["code"] == "rate_limited"
    assert int(last.headers["Retry-After"]) > 0


@respx.mock
def test_public_registration_needs_no_key(client):
    respx.post(f"{AUTH}/api/v1/clients").mock(return_value=httpx.Response(201, json={"client_id": "cli_x"}))
    resp = client.post("/api/v1/clients", json={"name": "Tienda"})
    assert resp.status_code == 201 and resp.json()["client_id"] == "cli_x"


@respx.mock
def test_timeout_is_504_and_breaker_opens(client):
    mock_valid_key()
    respx.get(f"{CAT}/api/v1/sets").mock(side_effect=httpx.ReadTimeout("lento"))
    h = {"X-API-Key": "tcg_ok"}
    for _ in range(5):
        resp = client.get("/api/v1/sets", headers=h)
        assert resp.status_code == 504
    # Con 5 fallas el circuito se abre y se responde 503 sin llamar al servicio.
    resp = client.get("/api/v1/sets", headers=h)
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "service_unavailable"


@respx.mock
def test_connection_error_is_503(client):
    mock_valid_key()
    respx.get(f"{CAT}/api/v1/sets").mock(side_effect=httpx.ConnectError("sin réplica"))
    assert client.get("/api/v1/sets", headers={"X-API-Key": "tcg_ok"}).status_code == 503


@respx.mock
def test_health_aggregates_services(client):
    for url in (AUTH, CAT, PRI):
        respx.get(f"{url}/health").mock(return_value=httpx.Response(200, json={"status": "ok"}))
    respx.get(f"{OCR}/health").mock(side_effect=httpx.ConnectError("caído"))
    body = client.get("/api/v1/health").json()
    assert body["status"] == "degraded"
    assert body["services"]["ocr"] == "down"
    assert body["services"]["catalog"] == "ok"


@respx.mock
def test_oversized_scan_rejected_at_gateway(client):
    mock_valid_key()
    big = b"0" * (6 * 1024 * 1024)
    resp = client.post(
        "/api/v1/cards/scan", headers={"X-API-Key": "tcg_ok"}, files={"image": ("c.png", big, "image/png")}
    )
    assert resp.status_code == 413


def test_openapi_lists_twelve_public_endpoints(client):
    paths = client.get("/openapi.json").json()["paths"]
    count = sum(len(methods) for methods in paths.values())
    assert count == 12
    assert "/internal/validate" not in paths


@respx.mock
def test_registration_is_limited_per_ip(client):
    respx.post(f"{AUTH}/api/v1/clients").mock(return_value=httpx.Response(201, json={"client_id": "cli_x"}))
    statuses = [client.post("/api/v1/clients", json={"name": "Tienda"}).status_code for _ in range(11)]
    assert statuses[:10] == [201] * 10
    assert statuses[10] == 429


@respx.mock
def test_registration_limit_uses_proxy_header_when_configured():
    respx.post(f"{AUTH}/api/v1/clients").mock(return_value=httpx.Response(201, json={"client_id": "cli_x"}))
    settings = Settings(auth_url=AUTH, redis_url="memory://", client_ip_header="CF-Connecting-IP", registrations_per_hour=1)
    with TestClient(create_app(settings)) as c:
        first = c.post("/api/v1/clients", json={"name": "Tienda"}, headers={"CF-Connecting-IP": "1.1.1.1"})
        other_ip = c.post("/api/v1/clients", json={"name": "Tienda"}, headers={"CF-Connecting-IP": "2.2.2.2"})
        repeated = c.post("/api/v1/clients", json={"name": "Tienda"}, headers={"CF-Connecting-IP": "1.1.1.1"})
    assert (first.status_code, other_ip.status_code, repeated.status_code) == (201, 201, 429)


def test_registration_body_is_validated_at_gateway(client):
    resp = client.post("/api/v1/clients", json={"name": "x"})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_request"


def test_openapi_documents_responses_and_errors(client):
    spec = client.get("/openapi.json").json()
    scan = spec["paths"]["/api/v1/cards/scan"]["post"]["responses"]
    assert {"200", "400", "401", "404", "413", "422", "429"} <= set(scan)
    assert scan["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/ScanResult")
    assert "ErrorResponse" in spec["components"]["schemas"]
    prices = spec["paths"]["/api/v1/cards/{card_id}/prices"]["get"]["responses"]["200"]
    assert prices["content"]["application/json"]["schema"]["$ref"].endswith("/CardPrices")


def test_cors_allows_browser_clients(client):
    r = client.options(
        "/api/v1/cards",
        headers={"Origin": "https://ejemplo.com", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "x-api-key"},
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] in ("*", "https://ejemplo.com")
    # Los errores también llevan CORS para que el navegador pueda leer el mensaje.
    r = client.get("/api/v1/cards?name=pika", headers={"Origin": "https://ejemplo.com"})
    assert r.status_code == 401
    assert "access-control-allow-origin" in r.headers


def test_web_app_is_served(client):
    r = client.get("/app", follow_redirects=False)
    assert r.status_code in (301, 302, 307)
    assert r.headers["location"].endswith("/app/")
    r = client.get("/app/")
    assert r.status_code == 200 and "TCGask" in r.text
    assert client.get("/app/app.js").status_code == 200
    # PWA: manifiesto, service worker e íconos.
    assert client.get("/app/manifest.json").json()["short_name"] == "TCGask"
    assert client.get("/app/sw.js").status_code == 200
    assert client.get("/app/icons/icon-512.png").headers["content-type"] == "image/png"
    assert "/app" not in client.get("/openapi.json").json()["paths"]
