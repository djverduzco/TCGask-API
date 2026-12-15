from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from auth_service.config import Settings
from auth_service.main import create_app


@pytest.fixture
def client(tmp_path):
    settings = Settings(database_url=f"sqlite+aiosqlite:///{tmp_path}/auth.db", db_create_all=True, redis_url="memory://")
    with TestClient(create_app(settings)) as c:
        yield c


def register(client, name="Tienda GDL"):
    resp = client.post("/api/v1/clients", json={"name": name, "email": "dev@ejemplo.com"})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_register_returns_key_once(client):
    body = register(client)
    assert body["client_id"].startswith("cli_")
    assert body["api_key"].startswith("tcg_")
    assert "warning" in body


def test_register_validates_body(client):
    resp = client.post("/api/v1/clients", json={"name": "x"})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_request"


def test_validate_valid_and_invalid_key(client):
    body = register(client)
    ok = client.get("/internal/validate", headers={"X-API-Key": body["api_key"]})
    assert ok.status_code == 200
    assert ok.json()["valida"] is True
    assert ok.json()["cliente_id"] == body["client_id"]

    bad = client.get("/internal/validate", headers={"X-API-Key": "tcg_falsa"})
    assert bad.status_code == 401
    assert bad.json() == {"error": {"code": "unauthorized", "message": "Llave inválida."}}


def test_create_list_and_revoke_keys(client):
    body = register(client)
    h = {"X-Cliente-ID": body["client_id"]}

    created = client.post("/api/v1/api-keys", json={"name": "móvil"}, headers=h)
    assert created.status_code == 201
    new_key = created.json()

    listed = client.get("/api/v1/api-keys", headers=h).json()["results"]
    assert len(listed) == 2
    assert all("api_key" not in k for k in listed)  # el valor nunca se vuelve a mostrar

    assert client.delete(f"/api/v1/api-keys/{new_key['key_id']}", headers=h).status_code == 204
    revoked = client.get("/internal/validate", headers={"X-API-Key": new_key["api_key"]})
    assert revoked.status_code == 401


def test_cannot_revoke_key_of_another_client(client):
    a = register(client, "Cliente A")
    b = register(client, "Cliente B")
    resp = client.delete(f"/api/v1/api-keys/{a['key_id']}", headers={"X-Cliente-ID": b["client_id"]})
    assert resp.status_code == 404  # no revela que la llave existe


def test_key_endpoints_require_client_identity(client):
    assert client.get("/api/v1/api-keys").status_code == 401


def test_expired_key_is_rejected(client):
    body = register(client)

    async def expire():
        from sqlalchemy import update

        from tcgask_common.models import ApiKey

        async with client.app.state.sessions() as s:
            await s.execute(
                update(ApiKey).values(expires_at=datetime.now(timezone.utc) - timedelta(days=1))
            )
            await s.commit()

    client.portal.call(expire)
    resp = client.get("/internal/validate", headers={"X-API-Key": body["api_key"]})
    assert resp.status_code == 401
    assert resp.json()["error"]["message"] == "La llave expiró."


def test_key_is_stored_only_as_hash(client):
    body = register(client)

    async def fetch_hashes():
        from sqlalchemy import select

        from tcgask_common.models import ApiKey

        async with client.app.state.sessions() as s:
            return list((await s.execute(select(ApiKey.key_hash))).scalars())

    hashes = client.portal.call(fetch_hashes)
    assert body["api_key"] not in hashes
    assert all(len(h) == 64 for h in hashes)


def test_health(client):
    assert client.get("/health").json()["status"] == "ok"
