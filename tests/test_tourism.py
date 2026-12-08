"""Tourism endpoint: English feed parsing, region/type filters."""

from __future__ import annotations

from .conftest import json_response


def tour_payload() -> dict:
    return {
        "response": {
            "header": {"resultCode": "0000", "resultMsg": "OK"},
            "body": {
                "items": {
                    "item": [
                        {
                            "contentid": "2947443",
                            "contenttypeid": "76",
                            "title": "Gyeongbokgung Palace",
                            "addr1": "161, Sajik-ro, Jongno-gu, Seoul",
                            "addr2": "",
                            "mapx": "126.9770413786",
                            "mapy": "37.5788222358",
                            "firstimage": "https://tong.visitkorea.or.kr/cms/resource/1.jpg",
                            "lDongRegnCd": "11",
                            "modifiedtime": "20261201120000",
                        },
                        {
                            "contentid": "2733963",
                            "contenttypeid": "85",
                            "title": "Seoul Lantern Festival",
                            "addr1": "Seoul",
                            "mapx": "0",
                            "mapy": "0",
                            "firstimage": "",
                            "lDongRegnCd": "11",
                        },
                    ]
                },
                "totalCount": 2,
            },
        }
    }


def test_tourism_listing(client, gateway):
    requests = gateway(lambda request: json_response(tour_payload()))
    response = client.get("/v1/tourism/search")
    assert response.status_code == 200
    body = response.json()
    assert body["type"] == "all"
    assert body["region"] == "all"
    assert body["total"] == 2
    first = body["items"][0]
    assert first["title"] == "Gyeongbokgung Palace"
    assert first["type"] == "attraction"
    assert first["latitude"] == 37.5788222358
    assert first["longitude"] == 126.9770413786
    assert first["image"].endswith("1.jpg")
    second = body["items"][1]
    assert second["type"] == "festival / event"
    assert second["latitude"] is None  # the feed's 0,0 means "no coordinate"
    assert second["image"] is None
    assert body["attribution"].startswith("한국관광공사")
    assert "EngService2/areaBasedList2" in str(requests[0].url)


def test_keyword_uses_search_endpoint(client, gateway):
    requests = gateway(lambda request: json_response(tour_payload()))
    body = client.get("/v1/tourism/search", params={"keyword": "palace"}).json()
    assert body["keyword"] == "palace"
    assert "searchKeyword2" in str(requests[0].url)
    assert "keyword=palace" in str(requests[0].url)


def test_region_type_and_limit(client, gateway):
    requests = gateway(lambda request: json_response(tour_payload()))
    body = client.get(
        "/v1/tourism/search",
        params={"region": "서울", "type": "festival", "limit": 1},
    ).json()
    assert body["type"] == "festival"
    assert len(body["items"]) == 1
    url = str(requests[0].url)
    assert "lDongRegnCd=11" in url
    assert "contentTypeId=85" in url
    assert "numOfRows=20" in url


def test_bad_type_is_rejected(client):
    assert client.get("/v1/tourism/search", params={"type": "museum"}).status_code == 422
    assert client.get("/v1/tourism/search", params={"limit": 0}).status_code == 422
