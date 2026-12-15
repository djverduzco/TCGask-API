from fastapi import APIRouter, Depends, Path, Query

from tcgask_common.pagination import Page

from ..dependencies import get_catalog
from ..schemas.catalog import CardSummary, Lang, SetDetail, SetSummary
from ..services.catalog import CatalogService

router = APIRouter(prefix="/api/v1/sets", tags=["expansiones"])

SET_ID = Path(pattern=r"^[A-Za-z0-9.\-]{1,30}$")


@router.get("", response_model=Page[SetSummary])
async def list_sets(
    lang: Lang = "es",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    catalog: CatalogService = Depends(get_catalog),
):
    return await catalog.list_sets(lang, page, limit)


@router.get("/{set_id}", response_model=SetDetail)
async def get_set(set_id: str = SET_ID, lang: Lang = "es", catalog: CatalogService = Depends(get_catalog)):
    return await catalog.get_set(set_id, lang)


@router.get("/{set_id}/cards", response_model=Page[CardSummary])
async def get_set_cards(
    set_id: str = SET_ID,
    lang: Lang = "es",
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=20, ge=1, le=100),
    catalog: CatalogService = Depends(get_catalog),
):
    return await catalog.set_cards(set_id, lang, page, limit)
