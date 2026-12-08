"""Runtime configuration.

Every value is read from the environment at call time, so a host can inject
secrets per process (Docker, Render, Fly.io, Koyeb) and tests can override a
budget without re-importing the module.

The data.go.kr service key is never logged, echoed in a response, or written to
disk by this API.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Where the local data.go.kr key may live when running from the workspace.
# The deployment host sets the same names as real environment variables.
_ENV_CANDIDATES = (
    Path.cwd() / ".env",
    PROJECT_ROOT / ".env",
    PROJECT_ROOT.parent / ".env",
    PROJECT_ROOT.parent.parent / ".env",
)


def _load_local_env() -> None:
    """Load the first local .env found (never overriding a real env var)."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # dotenv is a local convenience, not a requirement
        return
    for candidate in _ENV_CANDIDATES:
        if candidate.is_file():
            load_dotenv(candidate, override=False, interpolate=False)
            return


_load_local_env()


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


# --------------------------------------------------------------------------- #
# Identity
# --------------------------------------------------------------------------- #
SERVICE_NAME = "Korea Public Data API"
SERVICE_VERSION = "1.0.0"
USER_AGENT = f"korea-data-api/{SERVICE_VERSION}"


# --------------------------------------------------------------------------- #
# Upstream budget
#
# A public-data portal that stalls used to let one call hang for 150s on a
# hosted MCP server. Here every upstream request has a hard per-attempt timeout
# and the whole request has a budget, so the slowest possible answer is about
# UPSTREAM_BUDGET_SECONDS + one attempt.
# --------------------------------------------------------------------------- #
def http_timeout() -> float:
    """Per-attempt upstream timeout (seconds)."""
    return _coerce_float("UPSTREAM_HTTP_TIMEOUT_SECONDS", 6.0, minimum=1.0, maximum=30.0)


def http_max_attempts() -> int:
    return max(1, min(int(_coerce_float("UPSTREAM_MAX_ATTEMPTS", 2.0, 1, 4)), 4))


def upstream_budget() -> float:
    """Total upstream time one HTTP request to this API may spend."""
    return _coerce_float("UPSTREAM_BUDGET_SECONDS", 10.0, minimum=1.0, maximum=60.0)


def cache_wait_timeout() -> float:
    """How long a request may wait for another request's in-flight refresh."""
    return _coerce_float("CACHE_WAIT_TIMEOUT_SECONDS", 8.0, minimum=1.0, maximum=30.0)


def _coerce_float(name: str, default: float, minimum: float, maximum: float) -> float:
    try:
        value = float(_env(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(value, maximum))


# --------------------------------------------------------------------------- #
# Secrets
# --------------------------------------------------------------------------- #
def data_api_key() -> str:
    """data.go.kr OpenAPI key (free; one key covers every dataset below)."""
    return _env("DATA_GO_KR_API_KEY")


def rapidapi_proxy_secret() -> str:
    """RapidAPI gateway secret.

    Rapid's runtime appends ``X-RapidAPI-Proxy-Secret`` to every proxied
    request; the matching value is shown in Studio under
    Hub Listing > Gateway > Firewall Settings. Unset means the check is off,
    which is the local/testing mode.
    """
    return _env("RAPIDAPI_PROXY_SECRET")


def mcp_relay_secret() -> str:
    """Shared secret for the internal data.go.kr relay.

    Sent by trusted servers (the korea-data-mcp host) as ``X-MCP-Relay-Secret``
    on ``/internal/data-go-kr/...``. Unlike the RapidAPI check this one fails
    closed: while it is unset the relay answers 403 to everyone.
    """
    return _env("MCP_RELAY_SECRET")


# --------------------------------------------------------------------------- #
# Sources
# --------------------------------------------------------------------------- #
# Apple Music Marketing Tools RSS — public, no key required.
APPLE_RSS_BASE = "https://rss.marketingtools.apple.com/api/v2"
APPLE_COUNTRY = "kr"
APPLE_ALLOWED_LIMITS = (10, 25, 50, 100)

# K-Startup 지원사업 공고 (dataset 15125364)
KSTARTUP_ENDPOINTS = (
    "https://apis.data.go.kr/B552735/kisedKstartupService02/getAnnouncementInformation02",
    "https://apis.data.go.kr/B552735/kisedKstartupService01/getAnnouncementInformation01",
)
# 기업마당 지원사업 공고 (dataset 15157820)
BIZINFO_ENDPOINT = "https://apis.data.go.kr/1421000/bizinfo/pblancBsnsService"
# 국토교통부 아파트 매매 실거래가 상세 자료 (dataset 15126468)
APT_TRADE_ENDPOINT = (
    "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"
)
# 소상공인시장진흥공단 상가(상권)정보 (dataset 15012005)
STORE_ENDPOINT = "https://apis.data.go.kr/B553077/api/open/sdsc2/storeListInDong"
# 한국관광공사 영문 관광정보 (dataset 15101753)
TOUR_ENDPOINTS = (
    "https://apis.data.go.kr/B551011/EngService2/areaBasedList2",
    "https://apis.data.go.kr/B551011/EngService1/areaBasedList1",
)
TOUR_SEARCH_ENDPOINTS = (
    "https://apis.data.go.kr/B551011/EngService2/searchKeyword2",
    "https://apis.data.go.kr/B551011/EngService1/searchKeyword1",
)

# Cache lifetimes (seconds). Public feeds refresh daily at most; charts change
# faster. Caching keeps latency low and data.go.kr quota use small.
CACHE_TTL = {
    "charts": 300.0,
    "grants": 600.0,
    "realestate": 900.0,
    "tourism": 900.0,
}

# How many pages of announcements one grants request may walk (100 rows/page).
GRANT_SCAN_PAGES = 2
