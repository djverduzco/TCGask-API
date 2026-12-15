from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from tcgask_common.app_factory import configure_logging, setup_app

from .clients.internal import InternalClient
from .config import Settings
from .routers import scan
from .services.scan import ScanService
from .vision.reader import CardReader, TesseractReader


def create_app(settings: Settings | None = None, reader: CardReader | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        http = httpx.AsyncClient()
        app.state.settings = settings
        app.state.reader = reader or TesseractReader(settings.tesseract_lang, settings.tesseract_cmd)
        client = InternalClient(http, settings.catalog_url, settings.prices_url, settings.internal_timeout)
        app.state.scan = ScanService(app.state.reader, client, settings)
        yield
        await http.aclose()

    app = FastAPI(title="TCGask - Servicio OCR", version="0.1.0", lifespan=lifespan)
    setup_app(app)
    app.include_router(scan.router)

    @app.get("/health", tags=["estado"])
    async def health() -> dict:
        engine_ok = TesseractReader.available() if isinstance(app.state.reader, TesseractReader) else True
        return {"service": "ocr", "status": "ok" if engine_ok else "degraded", "tesseract": engine_ok}

    return app


app = create_app()
