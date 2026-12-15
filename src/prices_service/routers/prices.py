from fastapi import APIRouter, Depends, Path

from ..dependencies import get_prices_service
from ..schemas.prices import CardPrices, Market
from ..services.prices import PricesService

router = APIRouter(prefix="/api/v1/cards", tags=["precios"])


@router.get("/{card_id}/prices", response_model=CardPrices, response_model_exclude_none=True)
async def get_card_prices(
    card_id: str = Path(pattern=r"^[A-Za-z0-9.\-]{1,50}$"),
    market: Market | None = None,
    service: PricesService = Depends(get_prices_service),
):
    """Precios de TCGplayer (USD) y Cardmarket (EUR). stale=true si viene del respaldo."""
    return await service.get_prices(card_id, market)
