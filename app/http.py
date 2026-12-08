"""HTTP helpers for every data source.

All outbound calls go through :func:`get_json` / :func:`get_text` so retries,
timeouts, the data.go.kr error envelope and secret scrubbing live in one place.
A request that leaves this module can never carry the data.go.kr service key
into a log line or an error body.
"""

from __future__ import annotations

import asyncio
import contextvars
import logging
import re
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx

from . import config

# httpx logs every request URL at INFO level, and a data.go.kr URL carries the
# service key in its query string. Keep third-party HTTP logs at WARNING so a
# key can never reach a host's log viewer.
for _logger_name in ("httpx", "httpcore", "httpx2", "httpx2._client"):
    logging.getLogger(_logger_name).setLevel(logging.WARNING)


class ApiError(RuntimeError):
    """Upstream refused the request or returned an error envelope."""


class UpstreamTimeout(ApiError):
    """Upstream did not answer inside the time this request may spend."""


class UpstreamNotConfigured(ApiError):
    """The operator has not set the data.go.kr key for this deployment."""


# One API request sets a deadline; every outbound request is capped by the time
# left of it, so a chain of slow calls cannot add up to a hang.
_deadline: contextvars.ContextVar[float | None] = contextvars.ContextVar(
    "korea_data_api_upstream_deadline", default=None
)


@asynccontextmanager
async def time_budget(seconds: float | None = None) -> AsyncIterator[None]:
    """Cap the total upstream time this task may spend."""
    span = config.upstream_budget() if seconds is None else seconds
    token = _deadline.set(time.monotonic() + max(0.0, float(span)))
    try:
        yield
    finally:
        _deadline.reset(token)


def time_left() -> float | None:
    """Seconds left in the current request's upstream budget (None = open)."""
    end = _deadline.get()
    return None if end is None else end - time.monotonic()


_client: httpx.AsyncClient | None = None
_transport: httpx.AsyncBaseTransport | None = None


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    """Install an httpx transport (tests use ``httpx.MockTransport``)."""
    global _transport, _client
    _transport = transport
    if _client is not None and not _client.is_closed:
        # The old client is discarded, not awaited: tests install a transport
        # before the first request; production never calls this.
        _client = None


def client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            timeout=config.http_timeout(),
            headers={"User-Agent": config.USER_AGENT},
            follow_redirects=True,
            transport=_transport,
        )
    return _client


async def aclose() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+?82[-\s]?)?0?\d{1,2}[-.\s]?\d{3,4}[-.\s]?\d{4}(?!\d)"
)


def strip_contacts(text: Any) -> str:
    """Drop e-mail addresses and phone numbers from free-text fields."""
    value = _EMAIL_RE.sub(" ", str(text or ""))
    value = _PHONE_RE.sub(" ", value)
    return re.sub(r"\s+", " ", value).strip(" ,;/·-")


def scrub(text: Any) -> str:
    """Remove anything secret from text before it reaches a client.

    data.go.kr echoes the full request URL in some error messages, which would
    otherwise leak the service key into an API response.
    """
    value = str(text or "")
    key = config.data_api_key()
    if key:
        value = value.replace(key, "***")
    value = re.sub(r"(serviceKey=)[^&\s\"']+", r"\1***", value)
    return value


def mask_url(url: str) -> str:
    """Log-safe URL with secret query values replaced (defence in depth)."""
    parts = urlsplit(url)
    pairs = [
        (name, "***" if name.lower() in {"servicekey", "key", "apikey"} else value)
        for name, value in parse_qsl(parts.query)
    ]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(pairs), ""))


def _retryable(status: int) -> bool:
    return status in {408, 425, 429, 500, 502, 503, 504}


def _host(url: str) -> str:
    return urlsplit(url).netloc or url


async def _request(method: str, url: str, **kwargs: Any) -> httpx.Response:
    last_error: Exception | None = None
    for attempt in range(config.http_max_attempts()):
        left = time_left()
        timeout = config.http_timeout()
        if left is not None:
            if left <= 1.0:
                raise UpstreamTimeout(
                    f"{_host(url)} did not answer in time (public-data portal "
                    "slow or unreachable from this host)"
                )
            timeout = min(timeout, max(1.0, left))
        try:
            response = await client().request(method, url, timeout=timeout, **kwargs)
            if response.status_code < 400:
                return response
            if not _retryable(response.status_code):
                raise ApiError(
                    f"{_host(url)} answered HTTP {response.status_code}: "
                    f"{scrub(response.text[:300])}"
                )
            last_error = ApiError(f"{_host(url)} answered HTTP {response.status_code}")
        except httpx.TimeoutException:
            last_error = UpstreamTimeout(
                f"{_host(url)} did not answer within {timeout:.0f}s (public-data "
                "portal slow or unreachable from this host)"
            )
        except httpx.TransportError as exc:
            last_error = ApiError(f"{_host(url)} could not be reached: {scrub(exc)}")
        if attempt + 1 < config.http_max_attempts() and (time_left() or timeout) > 1.0:
            await asyncio.sleep(0.4 * (2**attempt))
    raise last_error or ApiError(f"{_host(url)} request failed")


def _portal_error(payload: Any) -> str | None:
    """Detect data.go.kr's error envelopes (JSON flavours)."""
    if not isinstance(payload, dict):
        return None
    header = (payload.get("OpenAPI_ServiceResponse") or {}).get("cmmMsgHeader")
    if isinstance(header, dict):
        code = str(header.get("returnReasonCode") or "")
        message = header.get("errMsg") or header.get("returnAuthMsg") or "unknown error"
        return f"{message} (code {code})"
    response = payload.get("response")
    if isinstance(response, dict):
        head = response.get("header") or {}
        code = str(head.get("resultCode") or "")
        if code and code not in {"00", "000", "0000"}:
            return f"{head.get('resultMsg') or 'unknown error'} (code {code})"
    head = payload.get("header")
    if isinstance(head, dict) and "resultCode" in head:
        code = str(head.get("resultCode") or "")
        if code and code not in {"00", "000", "0000"}:
            return f"{head.get('resultMsg') or 'unknown error'} (code {code})"
    return None


async def get_text(url: str, params: dict[str, Any] | None = None) -> str:
    response = await _request("GET", url, params=params)
    return response.text


async def get_json(url: str, params: dict[str, Any] | None = None) -> Any:
    response = await _request("GET", url, params=params)
    try:
        payload = response.json()
    except ValueError as exc:
        raise ApiError(f"{_host(url)} returned a non-JSON body") from exc
    error = _portal_error(payload)
    if error:
        raise ApiError(f"{_host(url)}: {scrub(error)}")
    return payload


def require_key() -> str:
    """Return the data.go.kr key or explain how the operator configures it."""
    key = config.data_api_key()
    if not key:
        raise UpstreamNotConfigured(
            "data.go.kr API key is not configured on this server "
            "(DATA_GO_KR_API_KEY). The K-Pop chart endpoint needs no key."
        )
    return key
