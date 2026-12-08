"""Startup grant endpoint: merging both feeds, filters, deadlines, contacts."""

from __future__ import annotations

from datetime import timedelta

from app.sources.startups import today_kst
from .conftest import json_response


def _dates(offset_open: int, offset_close: int) -> tuple[str, str]:
    today = today_kst()
    return (
        (today + timedelta(days=offset_open)).strftime("%Y.%m.%d"),
        (today + timedelta(days=offset_close)).strftime("%Y.%m.%d"),
    )


def feeds() -> dict:
    opening = _dates(-10, 30)
    closed = _dates(-40, -2)
    kstartup = {
        "data": [
            {
                "pbanc_sn": "1001",
                "biz_pbanc_nm": "[서울] 2026 창업지원 사업",
                "pbanc_ntrp_nm": "창업진흥원",
                "supt_biz_clsfc": "사업화 지원",
                "aply_trgt_ctnt": "예비창업자 문의 010-1234-5678 help@example.com",
                "supt_regin": "서울특별시",
                "pbanc_rcpt_bgng_dt": opening[0],
                "pbanc_rcpt_end_dt": opening[1],
                "rcrt_prgs_yn": "Y",
                "detl_pg_url": "www.k-startup.go.kr/web/1001",
            },
            {
                "pbanc_sn": "1002",
                "biz_pbanc_nm": "[경기] 마감된 지원사업",
                "pbanc_ntrp_nm": "경기창조경제혁신센터",
                "aply_trgt_ctnt": "중소기업",
                "supt_regin": "경기도",
                "pbanc_rcpt_bgng_dt": closed[0],
                "pbanc_rcpt_end_dt": closed[1],
                "rcrt_prgs_yn": "N",
            },
        ],
        "totalCount": 2,
    }
    bizinfo = {
        "jsonArray": [
            {
                "pblancId": "2001",
                "pblancNm": "2026년 수출바우처 참여기업 모집",
                "jrsdInsttNm": "중소벤처기업부",
                "pldirSportRealmLclasCodeNm": "수출",
                "trgetNm": "중소기업",
                "hashtags": "#전국",
                "reqstBeginEndDe": f"{opening[0]} ~ {opening[1]}",
                "pblancUrl": "https://www.bizinfo.go.kr/web/2001",
            }
        ],
        "totalCount": 1,
    }
    return {"kstartup": kstartup, "bizinfo": bizinfo}


def test_grants_merge_both_feeds(client, gateway):
    payloads = feeds()

    def handler(request):
        url = str(request.url)
        if "kisedKstartupService" in url:
            return json_response(payloads["kstartup"])
        if "bizinfo" in url:
            return json_response(payloads["bizinfo"])
        return json_response({}, 404)

    gateway(handler)
    response = client.get("/v1/startup/grants", params={"limit": 10})
    assert response.status_code == 200
    body = response.json()
    assert body["scanned"] == 3
    # the closed announcement is hidden by default
    assert body["matched"] == 2
    titles = [item["title"] for item in body["items"]]
    assert "2026년 수출바우처 참여기업 모집" in titles
    assert "마감된 지원사업" not in " ".join(titles)

    kstartup_item = next(item for item in body["items"] if item["source"] == "K-Startup")
    assert kstartup_item["region"] == "서울"
    assert kstartup_item["status"] == "open"
    assert kstartup_item["daysLeft"] == 30
    assert kstartup_item["endDate"] == (today_kst() + timedelta(days=30)).isoformat()
    assert kstartup_item["url"] == "https://www.k-startup.go.kr/web/1001"
    assert "@" not in kstartup_item["target"]
    assert "010-1234-5678" not in kstartup_item["target"]
    assert body["attribution"].startswith("K-Startup")

    biz_item = next(item for item in body["items"] if item["source"] == "bizinfo")
    assert biz_item["region"] == "전국"
    assert biz_item["id"] == "bizinfo:2001"


def test_include_closed_and_source_filter(client, gateway):
    payloads = feeds()

    def handler(request):
        url = str(request.url)
        return json_response(payloads["kstartup"] if "kisedKstartupService" in url else {"jsonArray": [], "totalCount": 0})

    gateway(handler)
    body = client.get(
        "/v1/startup/grants",
        params={"include_closed": "true", "source": "kstartup"},
    ).json()
    assert body["scanned"] == 2
    assert body["matched"] == 2
    assert {item["status"] for item in body["items"]} == {"open", "closed"}


def test_keyword_filter(client, gateway):
    payloads = feeds()

    def handler(request):
        url = str(request.url)
        return json_response(payloads["kstartup"] if "kisedKstartupService" in url else payloads["bizinfo"])

    gateway(handler)
    body = client.get("/v1/startup/grants", params={"keyword": "바우처"}).json()
    assert body["matched"] == 1
    assert body["items"][0]["id"] == "bizinfo:2001"


def test_region_filter(client, gateway):
    payloads = feeds()

    def handler(request):
        url = str(request.url)
        return json_response(payloads["kstartup"] if "kisedKstartupService" in url else payloads["bizinfo"])

    gateway(handler)
    # The 경기 announcement is closed, so only the nationwide bizinfo one remains.
    body = client.get("/v1/startup/grants", params={"region": "경기"}).json()
    assert [item["id"] for item in body["items"]] == ["bizinfo:2001"]

    body = client.get("/v1/startup/grants", params={"region": "서울"}).json()
    # The nationwide announcement is eligible anywhere.
    assert [item["id"] for item in body["items"]] == ["kstartup:1001", "bizinfo:2001"]

    body = client.get("/v1/startup/grants", params={"region": "부산"}).json()
    assert [item["id"] for item in body["items"]] == ["bizinfo:2001"]


def test_grants_without_key_explains_setup(client, monkeypatch):
    monkeypatch.delenv("DATA_GO_KR_API_KEY", raising=False)
    response = client.get("/v1/startup/grants")
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "upstream_not_configured"
    assert "DATA_GO_KR_API_KEY" in error["message"]


def test_grants_limit_validation(client):
    assert client.get("/v1/startup/grants", params={"limit": 51}).status_code == 422
    assert client.get("/v1/startup/grants", params={"source": "apify"}).status_code == 422
