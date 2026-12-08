"""Live smoke tests against the real Apple Music and data.go.kr feeds.

Run with::

    pytest -m live -v

They need outbound network. The data.go.kr tests also need
``DATA_GO_KR_API_KEY`` (loaded from work/korea-data-rapidapi/.env,
work/.env or /workspace/.env).
"""

from __future__ import annotations

import os
import time

import pytest

from app import config

pytestmark = pytest.mark.live

needs_key = pytest.mark.skipif(
    not config.data_api_key(), reason="DATA_GO_KR_API_KEY is not configured"
)


def _timed(client, path, **params):
    started = time.monotonic()
    response = client.get(path, params=params)
    return response, time.monotonic() - started


def _retry(client, path, attempts: int = 3, **params):
    """Apple's RSS gateway itself answers 504 in bursts; retry like a consumer would."""
    response = None
    for attempt in range(attempts):
        response = client.get(path, params=params)
        if response.status_code == 200:
            return response
        if attempt + 1 < attempts:
            time.sleep(1.5)
    return response


def test_live_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_live_kpop_chart(client):
    started = time.monotonic()
    response = _retry(client, "/v1/kpop/charts", limit=5)
    elapsed = time.monotonic() - started
    assert response.status_code == 200
    body = response.json()
    assert body["items"], body
    assert body["items"][0]["rank"] == 1
    assert body["items"][0]["title"]
    assert body["updated"], "Apple feed timestamp missing"
    assert elapsed < 40, f"took {elapsed:.1f}s"


@needs_key
def test_live_startup_grants(client):
    response, elapsed = _timed(client, "/v1/startup/grants", limit=3, include_closed=False)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["scanned"] > 0
    assert len(body["items"]) <= 3
    for item in body["items"]:
        assert item["source"] in {"K-Startup", "bizinfo"}
        assert item["title"]
    assert elapsed < 15, f"took {elapsed:.1f}s"


@needs_key
def test_live_realestate_trades(client):
    response, elapsed = _timed(client, "/v1/realestate/trades", district="강남구", limit=3)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["districtCode"] == "11680"
    assert body["month"] and len(body["month"]) == 7
    assert body["total"] > 0
    assert body["items"]
    assert body["summary"]["medianPriceManwon"] is not None
    prices = [item["priceManwon"] or 0 for item in body["items"]]
    assert prices == sorted(prices, reverse=True)
    assert elapsed < 15, f"took {elapsed:.1f}s"


@needs_key
def test_live_tourism_search(client):
    response, elapsed = _timed(
        client, "/v1/tourism/search", region="서울", limit=5
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] > 0
    assert body["items"]
    assert body["items"][0]["title"]
    assert elapsed < 15, f"took {elapsed:.1f}s"


@needs_key
def test_live_responses_never_contain_the_service_key(client):
    key = os.environ.get("DATA_GO_KR_API_KEY", "")
    assert key
    for path in (
        "/v1/startup/grants?limit=1",
        "/v1/realestate/trades?district=11680&limit=1",
        "/v1/tourism/search?limit=1",
    ):
        response = client.get(path)
        assert response.status_code == 200, response.text
        assert key not in response.text
