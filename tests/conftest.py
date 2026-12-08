"""Shared fixtures: a fake upstream for unit tests and a TestClient per test."""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import http as app_http  # noqa: E402
from app.cache import data_cache  # noqa: E402
from app.main import app  # noqa: E402


def json_response(payload, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=payload)


def text_response(text: str, status: int = 200) -> httpx.Response:
    return httpx.Response(status, text=text, headers={"Content-Type": "text/xml"})


@pytest.fixture(autouse=True)
def clean_state():
    data_cache.clear()
    yield
    data_cache.clear()
    app_http.set_transport(None)


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def gateway():
    """Install a fake upstream; the returned list records each request."""

    def install(handler):
        requests: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return handler(request)

        app_http.set_transport(httpx.MockTransport(record))
        return requests

    return install
