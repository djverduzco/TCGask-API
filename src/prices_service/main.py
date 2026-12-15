from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from tcgask_common.app_factory import configure_logging, setup_app
from tcgask_common.cache import build_cache
from tcgask_common.db import build_engine, build_sessionmaker
from tcgask_common.tcgdex import TcgdexClient

from .config import Settings
from .routers import prices
from .services.prices import PricesService


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        http = httpx.AsyncClient()
        cache = build_cache(settings.redis_url)
        engine = build_engine(settings.database_url) if settings.database_url else None
        sessions = build_sessionmaker(engine) if engine else None
        tcgdex = TcgdexClient(http, settings.tcgdex_base_url, settings.tcgdex_timeout, settings.tcgdex_retries)
        app.state.cache = cache
        app.state.prices = PricesService(tcgdex, cache, settings, sessions)
        yield
        await http.aclose()
        await cache.close()
        if engine:
            await engine.dispose()

    app = FastAPI(title="TCGask - Servicio de precios", version="0.1.0", lifespan=lifespan)
    setup_app(app)
    app.include_router(prices.router)

    @app.get("/health", tags=["estado"])
    async def health() -> dict:
        cache_ok = await app.state.cache.ping()
        return {"service": "prices", "status": "ok" if cache_ok else "degraded", "cache": cache_ok}

    return app


app = create_app()
