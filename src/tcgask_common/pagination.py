from typing import Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class Page(BaseModel, Generic[T]):
    page: int
    limit: int
    total: int
    results: list[T]


def paginate(items: list, page: int, limit: int) -> dict:
    start = (page - 1) * limit
    return {"page": page, "limit": limit, "total": len(items), "results": items[start : start + limit]}
