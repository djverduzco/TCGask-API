"""Reenvío de solicitudes a los microservicios (sin lógica de negocio)."""

import logging

import httpx
from fastapi import Request, Response

from tcgask_common.app_factory import CLIENT_ID_HEADER, REQUEST_ID_HEADER
from tcgask_common.errors import ApiError

from .upstreams import Upstream

logger = logging.getLogger(__name__)

# Encabezados del cliente que sí se reenvían. X-API-Key nunca llega a los servicios.
_FORWARD_HEADERS = ("content-type", "accept", "accept-language", "user-agent")
_RETURN_HEADERS = ("content-type", "retry-after", "cache-control")


async def call_upstream(
    http: httpx.AsyncClient,
    upstream: Upstream,
    method: str,
    path: str,
    *,
    params=None,
    headers: dict | None = None,
    content: bytes | None = None,
    timeout: float | None = None,
) -> httpx.Response:
    if not upstream.breaker.allow():
        raise ApiError(503, "service_unavailable", f"El servicio {upstream.name} no está disponible.")
    try:
        resp = await http.request(
            method,
            f"{upstream.base_url}{path}",
            params=params,
            headers=headers,
            content=content,
            timeout=timeout or upstream.timeout,
        )
    except httpx.TimeoutException as exc:
        upstream.breaker.record_failure()
        logger.warning("Timeout hacia %s%s", upstream.name, path)
        raise ApiError(504, "upstream_timeout", f"El servicio {upstream.name} no respondió a tiempo.") from exc
    except httpx.HTTPError as exc:
        upstream.breaker.record_failure()
        logger.warning("Error de conexión hacia %s: %s", upstream.name, exc)
        raise ApiError(503, "service_unavailable", f"El servicio {upstream.name} no está disponible.") from exc

    if resp.status_code >= 500:
        upstream.breaker.record_failure()
    else:
        upstream.breaker.record_success()
    return resp


async def forward(request: Request, upstream: Upstream) -> Response:
    headers = {k: v for k, v in request.headers.items() if k.lower() in _FORWARD_HEADERS}
    headers[REQUEST_ID_HEADER] = request.state.request_id
    client_id = getattr(request.state, "client_id", None)
    if client_id:
        headers[CLIENT_ID_HEADER] = client_id

    resp = await call_upstream(
        request.app.state.http,
        upstream,
        request.method,
        request.url.path,
        params=request.query_params,
        headers=headers,
        content=await request.body(),
    )
    out_headers = {k: v for k, v in resp.headers.items() if k.lower() in _RETURN_HEADERS}
    return Response(content=resp.content, status_code=resp.status_code, headers=out_headers)
