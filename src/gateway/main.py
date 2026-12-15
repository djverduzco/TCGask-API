import logging
import time
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request

from tcgask_common.app_factory import configure_logging, setup_app
from tcgask_common.cache import build_cache

from .config import Settings
from .routers import health, routes
from .services.upstreams import build_upstreams

logger = logging.getLogger("gateway")

DESCRIPTION = """
API REST para consultar cartas de Pokémon TCG, sus precios (TCGplayer y Cardmarket)
e identificarlas por fotografía. Fuente de datos: TCGdex API v2.

Autenticación: encabezado `X-API-Key` (obtenga una con `POST /api/v1/clients`).
Límite: 60 solicitudes por minuto por llave.
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.http = httpx.AsyncClient(
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=50)
        )
        app.state.cache = build_cache(settings.redis_url)
        app.state.upstreams = build_upstreams(settings)
        yield
        await app.state.http.aclose()
        await app.state.cache.close()

    app = FastAPI(title="TCGask API", version="0.1.0", description=DESCRIPTION, lifespan=lifespan)

    @app.middleware("http")
    async def timing(request: Request, call_next):
        start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - start) * 1000
        response.headers["X-Response-Time-ms"] = f"{elapsed_ms:.1f}"
        remaining = getattr(request.state, "rate_limit_remaining", None)
        if remaining is not None:
            response.headers["X-RateLimit-Limit"] = str(settings.rate_limit_per_minute)
            response.headers["X-RateLimit-Remaining"] = str(remaining)
        logger.info("%s %s -> %s (%.1f ms)", request.method, request.url.path, response.status_code, elapsed_ms)
        return response

    setup_app(app)  # el middleware de X-Request-ID queda como el más externo
    app.include_router(health.router)
    app.include_router(routes.public)
    app.include_router(routes.protected)
    return app


app = create_app()
