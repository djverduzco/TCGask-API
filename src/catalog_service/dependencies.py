from fastapi import Request

from .services.catalog import CatalogService


def get_catalog(request: Request) -> CatalogService:
    return request.app.state.catalog
