"""FastAPI application — four Korean public-data feeds behind one REST surface.

Run locally::

    uvicorn app.main:app --reload --port 8000
    curl -s localhost:8000/health
    curl -s "localhost:8000/v1/kpop/charts?limit=5"

Deploy: see DEPLOY_RAPIDAPI_KO.md (Render / Fly.io / Koyeb, all $0).
"""

from __future__ import annotations

import hmac
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import AsyncIterator, Literal

import httpx
from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, config, http
from .cache import data_cache
from .openapi import RAPID_DESCRIPTION_WITH_ENDPOINTS, to_openapi_30
from .schemas import (
    ChartResponse,
    ErrorResponse,
    GrantsResponse,
    HealthResponse,
    RealestateResponse,
    TourismResponse,
)
from .security import verify_proxy_secret
from .sources import kpop, realestate, startups, tourism

logger = logging.getLogger("korea_data_api")

TAGS_METADATA = [
    {"name": "Charts", "description": "Apple Music Korea most-played chart (no data.go.kr key needed)."},
    {"name": "Grants", "description": "K-Startup and 기업마당 startup/SME grant announcements."},
    {"name": "Real estate", "description": "Apartment sale transactions and commercial-district shop mix."},
    {"name": "Tourism", "description": "Korea Tourism Organization English tourism data."},
    {"name": "Health", "description": "Liveness probe used by the host and the RapidAPI health check."},
]


def now_kst() -> str:
    return datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logger.info("starting %s %s", config.SERVICE_NAME, __version__)
    try:
        yield
    finally:
        await http.aclose()


app = FastAPI(
    title=config.SERVICE_NAME,
    version=config.SERVICE_VERSION,
    description=RAPID_DESCRIPTION_WITH_ENDPOINTS,
    openapi_tags=TAGS_METADATA,
    contact={"name": "Korea Public Data API", "url": "https://github.com/hyungseok2051"},
    license_info={"name": "Source data: 공공누리 제1유형 (출처 표시)", "url": "https://www.kogl.or.kr/"},
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url=None,
)


# --------------------------------------------------------------------------- #
# OpenAPI: serve exactly the 3.0.2 document that RapidAPI imports
# --------------------------------------------------------------------------- #
_native_openapi = app.openapi


def _rapidapi_openapi() -> dict:
    if app.openapi_schema:
        return app.openapi_schema
    app.openapi_schema = to_openapi_30(_native_openapi())
    return app.openapi_schema


app.openapi = _rapidapi_openapi  # type: ignore[method-assign]


# --------------------------------------------------------------------------- #
# Error envelope
# --------------------------------------------------------------------------- #
def _error(status: int, code: str, message: str, hint: str | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": http.scrub(message), "hint": hint}},
    )


@app.exception_handler(http.UpstreamNotConfigured)
async def _not_configured(_: Request, exc: http.UpstreamNotConfigured) -> JSONResponse:
    return _error(
        503,
        "upstream_not_configured",
        str(exc),
        "The operator sets DATA_GO_KR_API_KEY on the deployment. /v1/kpop/charts works without it.",
    )


@app.exception_handler(http.UpstreamTimeout)
async def _timeout(_: Request, exc: http.UpstreamTimeout) -> JSONResponse:
    return _error(
        504,
        "upstream_timeout",
        str(exc),
        "The public-data portal did not answer within this API's 10-second budget. Retry shortly.",
    )


@app.exception_handler(http.ApiError)
async def _upstream_error(_: Request, exc: http.ApiError) -> JSONResponse:
    return _error(
        502,
        "upstream_error",
        str(exc),
        "The upstream feed refused or failed the request. Retrying in a minute usually works.",
    )


@app.exception_handler(ValueError)
async def _invalid_parameter(_: Request, exc: ValueError) -> JSONResponse:
    return _error(400, "invalid_parameter", str(exc), "Check the parameter values in the API schema.")


@app.exception_handler(RequestValidationError)
async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
    problems = "; ".join(
        f"{'.'.join(str(part) for part in error.get('loc', []))}: {error.get('msg', 'invalid')}"
        for error in exc.errors()
    )
    return _error(422, "validation_error", problems or "Invalid request.", "Check the API schema for allowed values.")


@app.exception_handler(StarletteHTTPException)
async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    if isinstance(detail, dict) and "code" in detail:
        return JSONResponse(status_code=exc.status_code, content={"error": detail})
    return _error(exc.status_code, f"http_{exc.status_code}", str(detail))


@app.exception_handler(Exception)
async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled error on %s: %s", request.url.path, http.scrub(exc))
    return _error(500, "internal_error", "The server hit an unexpected error.")


# --------------------------------------------------------------------------- #
# Shared dependencies
# --------------------------------------------------------------------------- #
async def _upstream_budget() -> AsyncIterator[None]:
    """Give every API request one hard upstream deadline."""
    async with http.time_budget():
        yield


router = APIRouter(
    dependencies=[Depends(verify_proxy_secret), Depends(_upstream_budget)],
)


def _cache_headers(
    response: Response, cached: bool, ttl: float, stale: bool = False
) -> None:
    response.headers["X-Cache"] = "STALE" if stale else ("HIT" if cached else "MISS")
    response.headers["Cache-Control"] = f"public, max-age={int(ttl)}"


# --------------------------------------------------------------------------- #
# Health and root
# --------------------------------------------------------------------------- #
@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["Health"],
    summary="Liveness check",
    description="Returns {'status': 'ok'} while the process serves traffic. Set this as the "
    "RapidAPI health-check URL and the host's health check path.",
)
async def health() -> dict:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
async def root() -> dict:
    return {
        "service": config.SERVICE_NAME,
        "version": __version__,
        "docs": "/docs",
        "openapi": "/openapi.json",
        "health": "/health",
        "endpoints": [
            "/v1/kpop/charts",
            "/v1/startup/grants",
            "/v1/realestate/trades",
            "/v1/tourism/search",
        ],
    }


# --------------------------------------------------------------------------- #
# 1. K-Pop charts
# --------------------------------------------------------------------------- #
@router.get(
    "/v1/kpop/charts",
    response_model=ChartResponse,
    tags=["Charts"],
    summary="Apple Music Korea most-played chart",
    description=(
        "What Korea is listening to right now, from Apple's official Marketing Tools RSS "
        "(no key required). Filter to K-Pop with `kpop_only=true`; the chart is cached for "
        "5 minutes."
    ),
    responses={502: {"model": ErrorResponse}, 504: {"model": ErrorResponse}},
)
async def kpop_charts(
    response: Response,
    chart_type: Literal["songs", "albums"] = Query(
        "songs", alias="type", description="Chart kind: songs or albums."
    ),
    limit: int = Query(10, ge=1, le=25, description="How many entries to return (1-25)."),
    kpop_only: bool = Query(False, description="Only entries tagged K-Pop."),
) -> dict:
    data, cached = await kpop.fetch_chart(chart_type, limit, kpop_only)
    data["fetchedAt"] = now_kst()
    _cache_headers(response, cached, config.CACHE_TTL["charts"], bool(data.get("stale")))
    return data


# --------------------------------------------------------------------------- #
# 2. Startup grants
# --------------------------------------------------------------------------- #
@router.get(
    "/v1/startup/grants",
    response_model=GrantsResponse,
    tags=["Grants"],
    summary="K-Startup / 기업마당 grant announcements",
    description=(
        "Newest Korean startup and SME support-programme announcements from K-Startup and "
        "기업마당 (bizinfo), filtered by keyword, province and open status and sorted newest "
        "first. Contacts are stripped; deadlines carry `daysLeft`."
    ),
    responses={
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
)
async def startup_grants(
    response: Response,
    keyword: str = Query("", description="Free-text match on title, organization, category, target."),
    region: str = Query("", description="Province name or short form, e.g. 서울 or 전국."),
    limit: int = Query(10, ge=1, le=50, description="How many announcements to return (1-50)."),
    include_closed: bool = Query(False, description="Include announcements whose application closed."),
    source: Literal["all", "kstartup", "bizinfo"] = Query(
        "all", description="Which feed to read: all, kstartup or bizinfo."
    ),
) -> dict:
    data, cached = await startups.search(
        keyword=keyword,
        region=region,
        limit=limit,
        include_closed=include_closed,
        source=source,
    )
    data["fetchedAt"] = now_kst()
    _cache_headers(response, cached, config.CACHE_TTL["grants"], bool(data.get("stale")))
    return data


# --------------------------------------------------------------------------- #
# 3. Real estate
# --------------------------------------------------------------------------- #
@router.get(
    "/v1/realestate/trades",
    response_model=RealestateResponse,
    tags=["Real estate"],
    summary="Apartment sale trades or commercial-district shop mix",
    description=(
        "`dataset=apartment` (default) returns reported apartment sale transactions for one "
        "district and contract month, with a price summary. `dataset=commercial` returns the "
        "registered shop mix for the district. District accepts a name (강남구) or a 5-digit "
        "법정동 code (11680); omit `month` to use the newest month the feed reports."
    ),
    responses={
        400: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
)
async def realestate_trades(
    response: Response,
    district: str = Query("11680", description="District name (강남구) or 5-digit code (11680)."),
    month: str | None = Query(
        None, pattern=r"^\d{4}-?\d{2}$", description="Contract month YYYYMM or YYYY-MM."
    ),
    dataset: Literal["apartment", "commercial"] = Query(
        "apartment", description="apartment trades or the commercial shop mix."
    ),
    limit: int = Query(20, ge=1, le=100, description="Trade rows to return (apartment only, 1-100)."),
) -> dict:
    code, _ = realestate.resolve_district(district)
    if dataset == "commercial":
        data, cached = await realestate.commercial(code)
    else:
        data, cached = await realestate.trades(code, month, limit)
    data["fetchedAt"] = now_kst()
    _cache_headers(response, cached, config.CACHE_TTL["realestate"], bool(data.get("stale")))
    return data


# --------------------------------------------------------------------------- #
# 4. Tourism
# --------------------------------------------------------------------------- #
@router.get(
    "/v1/tourism/search",
    response_model=TourismResponse,
    tags=["Tourism"],
    summary="English Korean attractions, festivals and more",
    description=(
        "Korea Tourism Organization's official English tourism data: attractions, festivals, "
        "cultural facilities, shopping, restaurants, lodging and leisure sports, with English "
        "titles, addresses and coordinates. Search by keyword, province and content type."
    ),
    responses={
        400: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
        504: {"model": ErrorResponse},
    },
)
async def tourism_search(
    response: Response,
    keyword: str = Query("", description="Free-text search such as hanok, BTS, cherry blossom."),
    region: str = Query("", description="Province name in Korean or English, e.g. 서울 or seoul."),
    content_type: Literal[
        "all", "attraction", "festival", "culture", "shopping", "restaurant", "lodging", "leports"
    ] = Query("all", alias="type", description="Content type filter."),
    limit: int = Query(10, ge=1, le=50, description="How many places to return (1-50)."),
) -> dict:
    data, cached = await tourism.search(keyword, region, content_type, limit)
    data["fetchedAt"] = now_kst()
    _cache_headers(response, cached, config.CACHE_TTL["tourism"], bool(data.get("stale")))
    return data


# --------------------------------------------------------------------------- #
# Internal relay for hosts whose egress cannot reach apis.data.go.kr
#
# MCPize runs on US Cloud Run, where the public-data portal's TCP is blocked.
# This Singapore instance reaches data.go.kr in 0.2-0.6 s, so a trusted server
# may borrow that route: GET/POST /internal/data-go-kr/<upstream path> is
# forwarded verbatim to https://apis.data.go.kr/<upstream path>, with the
# operator's service key injected when the caller has none.
#
# Kept out of the OpenAPI document RapidAPI imports, and gated on its own
# shared secret (never RapidAPI's), so no subscriber can reach it. Without
# MCP_RELAY_SECRET set the route fails closed.
# --------------------------------------------------------------------------- #
_DATA_GO_KR_BASE = "https://apis.data.go.kr/"
_RELAY_BUDGET_SECONDS = 10.0


async def _relay_budget() -> AsyncIterator[None]:
    """One bounded deadline for the whole relayed call (10 s)."""
    async with http.time_budget(_RELAY_BUDGET_SECONDS):
        yield


relay_router = APIRouter(include_in_schema=False, dependencies=[Depends(_relay_budget)])


@relay_router.api_route(
    "/internal/data-go-kr/{upstream_path:path}",
    methods=["GET", "POST"],
    response_class=Response,
)
async def data_go_kr_relay(
    upstream_path: str,
    request: Request,
    x_mcp_relay_secret: str | None = Header(
        default=None,
        alias="X-MCP-Relay-Secret",
        description="Shared secret of the internal relay client.",
    ),
) -> Response:
    expected = config.mcp_relay_secret()
    if (
        not expected
        or not x_mcp_relay_secret
        or not hmac.compare_digest(x_mcp_relay_secret, expected)
    ):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "forbidden",
                "message": "This endpoint is internal to the operator.",
                "hint": None,
            },
        )

    path = upstream_path.lstrip("/")
    if not path:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_parameter",
                "message": "Name the data.go.kr path to relay, e.g. /B552735/.../getAnnouncementInformation02.",
                "hint": None,
            },
        )

    key = http.require_key()

    # Forward the caller's query string untouched, except that an empty
    # serviceKey (an MCP host that holds no portal key) is replaced by ours.
    params = [
        (name, value)
        for name, value in request.query_params.multi_items()
        if not (name.lower() == "servicekey" and not value.strip())
    ]
    if not any(name.lower() == "servicekey" for name, _ in params):
        params.append(("serviceKey", key))

    headers: dict[str, str] = {}
    content_type = request.headers.get("content-type")
    if content_type:
        headers["Content-Type"] = content_type

    body = await request.body() if request.method == "POST" else None
    left = http.time_left()
    timeout = max(1.0, min(_RELAY_BUDGET_SECONDS, left if left is not None else _RELAY_BUDGET_SECONDS))

    try:
        upstream = await http.client().request(
            request.method,
            _DATA_GO_KR_BASE + path,
            params=params,
            content=body,
            headers=headers,
            timeout=timeout,
        )
    except httpx.TimeoutException as exc:
        raise http.UpstreamTimeout(
            f"apis.data.go.kr did not answer within {timeout:.0f}s from the relay"
        ) from exc
    except httpx.TransportError as exc:
        raise http.ApiError(
            f"apis.data.go.kr could not be reached from the relay: {http.scrub(exc)}"
        ) from exc

    upstream_type = upstream.headers.get("content-type", "application/octet-stream")
    if any(kind in upstream_type for kind in ("json", "xml", "text")):
        # The portal sometimes echoes the request URL in its error body.
        payload = http.scrub(upstream.text).encode("utf-8")
        upstream_type = upstream_type.split(";", 1)[0].strip() or "text/plain"
    else:
        payload = upstream.content

    return Response(
        content=payload,
        status_code=upstream.status_code,
        media_type=upstream_type,
        headers={"X-Relay": "data-go-kr"},
    )


app.include_router(router)
app.include_router(relay_router)


# --------------------------------------------------------------------------- #
# Test/local helper
# --------------------------------------------------------------------------- #
def reset_state() -> None:
    """Clear the in-memory cache (used by tests)."""
    data_cache.clear()
