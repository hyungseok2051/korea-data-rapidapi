"""Health, root and error-envelope basics."""

from __future__ import annotations


def test_health_returns_exact_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_root_lists_endpoints(client):
    body = client.get("/").json()
    assert body["service"] == "Korea Public Data API"
    for path in (
        "/v1/kpop/charts",
        "/v1/startup/grants",
        "/v1/realestate/trades",
        "/v1/tourism/search",
    ):
        assert path in body["endpoints"]


def test_unknown_path_uses_error_envelope(client):
    response = client.get("/v1/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "http_404"
