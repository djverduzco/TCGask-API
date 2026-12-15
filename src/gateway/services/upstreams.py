"""Registro de servicios internos: URL, tiempo límite y circuit breaker."""

from dataclasses import dataclass, field

from ..config import Settings
from .circuit_breaker import CircuitBreaker


@dataclass
class Upstream:
    name: str
    base_url: str
    timeout: float
    breaker: CircuitBreaker = field(repr=False)


def build_upstreams(s: Settings) -> dict[str, Upstream]:
    def make(name: str, url: str, timeout: float) -> Upstream:
        return Upstream(name, url.rstrip("/"), timeout, CircuitBreaker(s.breaker_failures, s.breaker_window, s.breaker_reset))

    return {
        "auth": make("auth", s.auth_url, s.auth_timeout),
        "catalog": make("catalog", s.catalog_url, s.catalog_timeout),
        "prices": make("prices", s.prices_url, s.prices_timeout),
        "ocr": make("ocr", s.ocr_url, s.ocr_timeout),
    }
