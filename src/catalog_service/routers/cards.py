from fastapi import APIRouter, Depends, Path, Query

from tcgask_common.pagination import Page

from ..dependencies import get_catalog
from ..schemas.catalog import CardDetail, CardSummary, Lang
from ..services.catalog import CatalogService

router = APIRouter(prefix="/api/v1/cards", tags=["cartas"])


@router.get("", response_model=Page[CardSummary])
async def search_cards(
    name: str | None = Query(default=None, min_length=2, max_length=50),
    set: str | None = Query(default=None, pattern=r"^[A-Za-z0-9.\-]{1,30}$"),
    number: str | None = Query(default=None, pattern=r"^[A-Za-z0-9]{1,10}(/[A-Za-z0-9]{1,10})?$"),
    hp: int | None = Query(default=None, ge=10, le=500, description="Puntos de vida (PS) exactos; solo con name"),
    lang: Lang = "es",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    catalog: CatalogService = Depends(get_catalog),
):
    """Busca cartas por nombre, expansión o número de colección."""
    return await catalog.search_cards(name, set, number, lang, page, limit, hp)


@router.get("/{card_id}", response_model=CardDetail)
async def get_card(
    card_id: str = Path(pattern=r"^[A-Za-z0-9.\-]{1,50}$"),
    lang: Lang = "es",
    catalog: CatalogService = Depends(get_catalog),
):
    return await catalog.get_card(card_id, lang)
