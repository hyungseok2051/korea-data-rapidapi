"""Failure paths: secret scrubbing, bounded timeouts, missing configuration."""

from __future__ import annotations

import asyncio
import logging
import os
import time

import httpx

from app import config, http
from .conftest import json_response


class SlowTransport(httpx.AsyncBaseTransport):
    """Async transport that stalls, so multi-call budgets are really exercised."""

    def __init__(self, delay: float, payload: dict | None = None) -> None:
        self.delay = delay
        self.payload = payload or {}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(self.delay)
        return httpx.Response(200, json=self.payload)


class TimeoutTransport(httpx.AsyncBaseTransport):
    """Async transport that raises the same error a real read timeout produces."""

    def __init__(self, delay: float = 0.2) -> None:
        self.delay = delay
        self.timeouts: list[dict] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.timeouts.append(request.extensions.get("timeout", {}))
        await asyncio.sleep(self.delay)
        raise httpx.ReadTimeout("upstream read timed out", request=request)


def test_scrub_removes_key_from_text(monkeypatch):
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "SECRETKEY1234567890")
    assert http.scrub("serviceKey=SECRETKEY1234567890&page=1") == "serviceKey=***&page=1"
    assert http.scrub("등록되지 않은 서비스키 SECRETKEY1234567890") == "등록되지 않은 서비스키 ***"


def test_upstream_error_body_cannot_leak_key(client, gateway, monkeypatch):
    key = os.environ.get("DATA_GO_KR_API_KEY") or "SECRETKEY1234567890"
    monkeypatch.setenv("DATA_GO_KR_API_KEY", key)

    def handler(request):
        return json_response(
            {
                "OpenAPI_ServiceResponse": {
                    "cmmMsgHeader": {
                        "errMsg": f"등록되지 않은 서비스키 (serviceKey={key})",
                        "returnReasonCode": "30",
                    }
                }
            }
        )

    gateway(handler)
    response = client.get("/v1/startup/grants")
    assert response.status_code == 502
    assert key not in response.text
    assert "***" in response.text
    assert response.json()["error"]["code"] == "upstream_error"


def test_httpx_url_logging_is_silenced():
    # httpx logs every request URL at INFO, and data.go.kr URLs carry the key.
    for name in ("httpx", "httpcore"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING


def test_slow_upstream_returns_504_within_the_budget(client, monkeypatch):
    monkeypatch.setenv("UPSTREAM_BUDGET_SECONDS", "1.5")
    monkeypatch.setenv("UPSTREAM_HTTP_TIMEOUT_SECONDS", "1")
    transport = TimeoutTransport(delay=0.2)
    http.set_transport(transport)

    started = time.monotonic()
    response = client.get("/v1/kpop/charts")
    elapsed = time.monotonic() - started

    assert response.status_code == 504
    assert response.json()["error"]["code"] == "upstream_timeout"
    assert elapsed < 2.5, f"request took {elapsed:.1f}s — the budget is not bounded"
    # Each attempt carried a timeout no larger than this request's budget.
    assert transport.timeouts
    assert all(item.get("read", 99) <= 1.5 for item in transport.timeouts)


def test_multi_call_endpoint_stays_inside_the_budget(client, monkeypatch):
    monkeypatch.setenv("UPSTREAM_BUDGET_SECONDS", "1.2")
    monkeypatch.setenv("UPSTREAM_HTTP_TIMEOUT_SECONDS", "1")
    transport = TimeoutTransport(delay=0.2)
    http.set_transport(transport)

    started = time.monotonic()
    response = client.get("/v1/startup/grants")
    elapsed = time.monotonic() - started

    # Both feeds time out; the caller gets a gateway timeout, not a hang.
    assert response.status_code == 504
    assert elapsed < 3.0, f"request took {elapsed:.1f}s — the budget is not bounded"
    assert all(item.get("read", 99) <= 1.2 for item in transport.timeouts)


def test_missing_key_is_a_clear_503(client, monkeypatch):
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    for path in ("/v1/startup/grants", "/v1/realestate/trades", "/v1/tourism/search"):
        response = client.get(path)
        assert response.status_code == 503, path
        body = response.json()["error"]
        assert body["code"] == "upstream_not_configured"
        assert "DATA_GO_KR_API_KEY" in body["message"]


def test_chart_works_without_any_key(client, gateway, monkeypatch):
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    gateway(lambda request: json_response({"feed": {"results": [
        {"name": "Song", "artistName": "Artist", "genres": []}
    ]}}))
    assert client.get("/v1/kpop/charts").status_code == 200


def test_upstream_http_error_is_502(client, gateway):
    gateway(lambda request: httpx.Response(400, text="bad request"))
    response = client.get("/v1/kpop/charts")
    assert response.status_code == 502
    assert "HTTP 400" in response.json()["error"]["message"]


def test_uninterruptible_stall_is_still_bounded(client, monkeypatch):
    """A transport that ignores the timeout cannot keep the API hanging."""
    monkeypatch.setenv("UPSTREAM_BUDGET_SECONDS", "1.2")
    monkeypatch.setenv("UPSTREAM_HTTP_TIMEOUT_SECONDS", "1")
    http.set_transport(SlowTransport(delay=0.7, payload={"data": [], "jsonArray": []}))

    started = time.monotonic()
    response = client.get("/v1/startup/grants")
    elapsed = time.monotonic() - started

    assert response.status_code in {200, 502, 504}
    assert elapsed < 4.0, f"request took {elapsed:.1f}s — the budget is not bounded"


def test_validation_errors_use_the_error_envelope(client):
    response = client.get("/v1/kpop/charts", params={"limit": 0})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert "limit" in error["message"]


def test_budget_settings_are_clamped(monkeypatch):
    monkeypatch.setenv("UPSTREAM_BUDGET_SECONDS", "0.01")
    assert config.upstream_budget() == 1.0
    monkeypatch.setenv("UPSTREAM_BUDGET_SECONDS", "999")
    assert config.upstream_budget() == 60.0