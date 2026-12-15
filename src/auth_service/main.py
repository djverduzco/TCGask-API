from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import text

from tcgask_common.app_factory import configure_logging, setup_app
from tcgask_common.cache import build_cache
from tcgask_common.db import build_engine, build_sessionmaker, create_all

from .config import Settings
from .routers import api_keys, clients, internal


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = build_engine(settings.database_url)
        if settings.db_create_all:
            await create_all(engine)
        app.state.settings = settings
        app.state.engine = engine
        app.state.sessions = build_sessionmaker(engine)
        app.state.cache = build_cache(settings.redis_url)
        yield
        await app.state.cache.close()
        await engine.dispose()

    app = FastAPI(title="TCGask - Servicio de autenticación", version="0.1.0", lifespan=lifespan)
    setup_app(app)
    app.include_router(clients.router)
    app.include_router(api_keys.router)
    app.include_router(internal.router)

    @app.get("/health", tags=["estado"])
    async def health() -> dict:
        db_ok = True
        try:
            async with app.state.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception:
            db_ok = False
        return {"service": "auth", "status": "ok" if db_ok else "degraded", "database": db_ok}

    return app


app = create_app()
