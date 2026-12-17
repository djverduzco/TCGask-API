import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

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
    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    if origins:
        # Se agrega al final para quedar como el más externo: así también las respuestas
        # de error (401, 429...) llevan los encabezados CORS y el navegador puede leerlas.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
            allow_headers=["X-API-Key", "Content-Type", "X-Request-ID"],
            expose_headers=["X-Request-ID", "X-RateLimit-Limit", "X-RateLimit-Remaining", "Retry-After", "X-Response-Time-ms"],
            max_age=600,
        )
    app.include_router(health.router)
    app.include_router(routes.public)
    app.include_router(routes.protected)
    _mount_web(app, settings.web_dir)
    return app


def _mount_web(app: FastAPI, web_dir: str) -> None:
    """Sirve la app web (carpeta web/) en /app si existe."""
    if not web_dir:
        return
    path = Path(web_dir)
    if not path.is_absolute():
        # Relativa a la raíz del proyecto (src/gateway/main.py -> ../../).
        path = Path(__file__).resolve().parents[2] / web_dir
    if not (path / "index.html").is_file():
        logger.info("App web no encontrada en %s; /app desactivado", path)
        return

    @app.get("/app", include_in_schema=False)
    async def app_redirect() -> RedirectResponse:
        return RedirectResponse("/app/")

    app.mount("/app", StaticFiles(directory=path, html=True), name="web")


app = create_app()
