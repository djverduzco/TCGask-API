from fastapi import Request

from .services.prices import PricesService


def get_prices_service(request: Request) -> PricesService:
    return request.app.state.prices
