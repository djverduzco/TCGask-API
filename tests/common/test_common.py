import httpx
import pytest
import respx

from gateway.services.circuit_breaker import CircuitBreaker
from tcgask_common.cache import MemoryCache, cached_with_backup
from tcgask_common.errors import ApiError
from tcgask_common.tcgdex import TcgdexClient, map_card_detail
from tests.fixtures.tcgdex_data import CARD_BASE1_4


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_circuit_breaker_opens_after_five_failures_and_recovers():
    clock = FakeClock()
    breaker = CircuitBreaker(failures=5, window=30, reset_after=30, clock=clock)
    for _ in range(4):
        breaker.record_failure()
    assert breaker.state == "closed"
    breaker.record_failure()
    assert breaker.state == "open" and not breaker.allow()
    clock.now = 31
    assert breaker.state == "half_open" and breaker.allow()
    breaker.record_success()
    assert breaker.state == "closed"


def test_circuit_breaker_ignores_old_failures():
    clock = FakeClock()
    breaker = CircuitBreaker(failures=5, window=30, reset_after=30, clock=clock)
    for i in range(4):
        clock.now = i
        breaker.record_failure()
    clock.now = 40  # las anteriores ya salieron de la ventana de 30 s
    breaker.record_failure()
    assert breaker.state == "closed"


async def test_cached_with_backup_returns_stale_copy_when_source_fails():
    cache = MemoryCache()
    calls = {"n": 0}

    async def ok():
        calls["n"] += 1
        return {"v": 1}

    data, stale, _ = await cached_with_backup(cache, "k", 60, 600, ok)
    assert data == {"v": 1} and stale is False
    await cache.delete("k:fresh")  # simula que expiró la copia vigente

    async def fail():
        raise RuntimeError("TCGdex caído")

    data, stale, _ = await cached_with_backup(cache, "k", 60, 600, fail)
    assert data == {"v": 1} and stale is True
    assert calls["n"] == 1


async def test_memory_cache_incr():
    cache = MemoryCache()
    assert await cache.incr("x", 60) == 1
    assert await cache.incr("x", 60) == 2


@respx.mock
async def test_tcgdex_client_retries_once_then_502():
    route = respx.get("https://t.test/v2/en/cards/x").mock(return_value=httpx.Response(500))
    async with httpx.AsyncClient() as http:
        client = TcgdexClient(http, "https://t.test/v2", retries=1)
        with pytest.raises(ApiError) as exc:
            await client.get("en", "cards/x")
    assert exc.value.status_code == 502
    assert route.call_count == 2


@respx.mock
async def test_tcgdex_client_timeout_gives_504():
    respx.get("https://t.test/v2/en/cards/x").mock(side_effect=httpx.ReadTimeout("lento"))
    async with httpx.AsyncClient() as http:
        client = TcgdexClient(http, "https://t.test/v2", retries=0)
        with pytest.raises(ApiError) as exc:
            await client.get("en", "cards/x")
    assert exc.value.status_code == 504


def test_map_card_detail():
    detail = map_card_detail(CARD_BASE1_4)
    assert detail["number"] == "4/102"
    assert detail["set"] == "Base Set"
    assert detail["attacks"][0]["damage"] == "100"
    assert detail["weakness"] == {"type": "Water", "value": "×2"}
    assert detail["retreat_cost"] == 3
