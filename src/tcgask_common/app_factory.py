"""Piezas comunes para construir cada aplicación FastAPI."""

import logging
import uuid

from fastapi import FastAPI, Request

from .errors import install_error_handlers

REQUEST_ID_HEADER = "X-Request-ID"
CLIENT_ID_HEADER = "X-Cliente-ID"


def configure_logging(level: str) -> None:
    logging.basicConfig(
        level=level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def setup_app(app: FastAPI) -> FastAPI:
    install_error_handlers(app)

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get(REQUEST_ID_HEADER) or str(uuid.uuid4())
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response

    return app
