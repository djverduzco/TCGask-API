import asyncio

from fastapi import APIRouter, Request

from ..services.proxy import call_upstream

router = APIRouter(prefix="/api/v1", tags=["estado"])


@router.get("/health", summary="Estado general del servicio")
async def health(request: Request) -> dict:
    upstreams = request.app.state.upstreams
    timeout = request.app.state.settings.health_timeout

    async def check(name: str) -> tuple[str, str]:
        try:
            resp = await call_upstream(
                request.app.state.http, upstreams[name], "GET", "/health", timeout=timeout
            )
            return name, resp.json().get("status", "ok") if resp.status_code == 200 else "down"
        except Exception:
            return name, "down"

    results = dict(await asyncio.gather(*(check(n) for n in upstreams)))
    cache_ok = await request.app.state.cache.ping()
    overall = "ok" if cache_ok and all(v == "ok" for v in results.values()) else "degraded"
    return {"status": overall, "version": request.app.version, "cache": cache_ok, "services": results}
