"""K-Pop chart endpoint: normalisation, filters, limits and caching."""

from __future__ import annotations

from .conftest import json_response


def chart_payload() -> dict:
    return {
        "feed": {
            "updated": "Tue, 08 Dec 2026 01:00:00 +0000",
            "results": [
                {
                    "name": "Song A",
                    "artistName": "Artist One",
                    "releaseDate": "2026-11-01",
                    "genres": [{"name": "K-Pop"}],
                    "url": "https://music.apple.com/kr/song/a",
                    "artworkUrl100": "https://is1.mzstatic.com/a/100x100bb.jpg",
                },
                {
                    "name": "Song B",
                    "artistName": "Artist Two",
                    "releaseDate": "2026-10-01",
                    "genres": [{"name": "Pop"}, {"name": "Dance"}],
                    "url": "https://music.apple.com/kr/song/b",
                    "artworkUrl100": "https://is1.mzstatic.com/b/100x100bb.jpg",
                },
            ],
        }
    }


def test_default_chart(client, gateway):
    requests = gateway(lambda request: json_response(chart_payload()))
    response = client.get("/v1/kpop/charts")
    assert response.status_code == 200
    body = response.json()
    assert body["chart"].startswith("Apple Music Korea")
    assert body["country"] == "kr"
    assert body["updated"] == "2026-12-08 10:00 KST"
    assert body["totalInChart"] == 2
    assert body["kpopOnly"] is False
    assert [item["rank"] for item in body["items"]] == [1, 2]
    assert body["items"][0]["isKpop"] is True
    assert body["items"][1]["isKpop"] is False
    assert body["items"][0]["artworkUrl"].endswith("/1000x1000bb.jpg")
    assert body["attribution"].startswith("Apple Music Marketing Tools RSS")
    assert body["fetchedAt"]
    assert response.headers["X-Cache"] == "MISS"
    assert "/kr/music/most-played/10/songs.json" in str(requests[0].url)


def test_kpop_only_filter(client, gateway):
    gateway(lambda request: json_response(chart_payload()))
    body = client.get("/v1/kpop/charts", params={"kpop_only": "true"}).json()
    assert body["kpopOnly"] is True
    assert [item["title"] for item in body["items"]] == ["Song A"]


def test_albums_chart_uses_albums_feed(client, gateway):
    requests = gateway(lambda request: json_response(chart_payload()))
    body = client.get("/v1/kpop/charts", params={"type": "albums", "limit": 2}).json()
    assert body["chart"].endswith("most-played albums")
    assert "/10/albums.json" in str(requests[0].url)


def test_limit_validation(client):
    assert client.get("/v1/kpop/charts", params={"limit": 0}).status_code == 422
    assert client.get("/v1/kpop/charts", params={"limit": 200}).status_code == 422
    assert client.get("/v1/kpop/charts", params={"type": "playlists"}).status_code == 422


def test_second_call_is_cached(client, gateway):
    requests = gateway(lambda request: json_response(chart_payload()))
    first = client.get("/v1/kpop/charts")
    second = client.get("/v1/kpop/charts")
    assert first.headers["X-Cache"] == "MISS"
    assert second.headers["X-Cache"] == "HIT"
    assert second.json()["items"] == first.json()["items"]
    assert len(requests) == 1


def test_last_good_chart_is_served_when_apple_is_down(client, gateway):
    from app.cache import data_cache

    gateway(lambda request: json_response(chart_payload()))
    first = client.get("/v1/kpop/charts")
    assert first.status_code == 200
    assert first.json()["stale"] is False

    # expire the entry, then make the upstream fail
    data_cache.set("charts:songs:10", data_cache.get_stale("charts:songs:10"), -1.0)
    gateway(lambda request: json_response({"error": "down"}, 503))

    second = client.get("/v1/kpop/charts")
    assert second.status_code == 200
    assert second.json()["stale"] is True
    assert second.headers["X-Cache"] == "STALE"
    assert second.json()["items"] == first.json()["items"]
