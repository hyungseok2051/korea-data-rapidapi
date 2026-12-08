"""RapidAPI gateway verification: on when configured, off when unset."""

from __future__ import annotations

import pytest

from .conftest import json_response

SECRET = "proxy-secret-for-tests-123"


@pytest.fixture
def chart_upstream(gateway):
    return gateway(lambda request: json_response({"feed": {"results": [
        {"name": "Song", "artistName": "Artist", "genres": [{"name": "K-Pop"}]}
    ]}}))


def test_secret_disabled_by_default(client, chart_upstream):
    assert client.get("/v1/kpop/charts").status_code == 200


def test_secret_enforced_when_set(client, chart_upstream, monkeypatch):
    monkeypatch.setenv("RAPIDAPI_PROXY_SECRET", SECRET)

    missing = client.get("/v1/kpop/charts")
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "forbidden"

    wrong = client.get("/v1/kpop/charts", headers={"X-RapidAPI-Proxy-Secret": "nope"})
    assert wrong.status_code == 403

    correct = client.get("/v1/kpop/charts", headers={"X-RapidAPI-Proxy-Secret": SECRET})
    assert correct.status_code == 200


def test_health_stays_open_for_host_probes(client, monkeypatch):
    monkeypatch.setenv("RAPIDAPI_PROXY_SECRET", SECRET)
    assert client.get("/health").status_code == 200


def test_openapi_stays_open_for_studio_import(client, monkeypatch):
    monkeypatch.setenv("RAPIDAPI_PROXY_SECRET", SECRET)
    assert client.get("/openapi.json").status_code == 200
