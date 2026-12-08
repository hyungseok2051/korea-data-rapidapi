"""Real-estate endpoint: XML parsing, month handling, district lookup, shop mix."""

from __future__ import annotations

from datetime import date

from app.sources.realestate import today_kst, _shift_month
from .conftest import json_response, text_response

APT_XML = """<?xml version="1.0" encoding="UTF-8"?>
<response>
  <header><resultCode>000</resultCode><resultMsg>OK</resultMsg></header>
  <body>
    <items>
      <item>
        <aptNm>은마</aptNm><umdNm>대치동</umdNm><excluUseAr>84.99</excluUseAr>
        <dealAmount>2,450,000</dealAmount><floor>11</floor><buildYear>1979</buildYear>
        <dealYear>2026</dealYear><dealMonth>11</dealMonth><dealDay>3</dealDay>
        <dealingGbn>중개거래</dealingGbn><cdealType></cdealType><sggCd>11680</sggCd>
      </item>
      <item>
        <aptNm>래미안대치팰리스</aptNm><umdNm>대치동</umdNm><excluUseAr>84.5</excluUseAr>
        <dealAmount>3,300,000</dealAmount><floor>22</floor><buildYear>2015</buildYear>
        <dealYear>2026</dealYear><dealMonth>11</dealMonth><dealDay>18</dealDay>
        <dealingGbn>중개거래</dealingGbn><cdealType>O</cdealType><sggCd>11680</sggCd>
      </item>
    </items>
    <totalCount>2</totalCount>
  </body>
</response>
"""

STORE_JSON = {
    "body": {
        "totalCount": 1450,
        "items": [
            {"bizesNm": "강남커피", "indsMclsNm": "커피전문점", "adongNm": "역삼동", "rdnm": "서울 강남구 테헤란로 1"},
            {"bizesNm": "한솥도시락", "indsMclsNm": "한식음식점", "adongNm": "역삼동", "rdnm": "서울 강남구 테헤란로 2"},
            {"bizesNm": "24시편의점", "indsMclsNm": "편의점", "adongNm": "역삼동", "rdnm": "서울 강남구 테헤란로 3"},
        ],
    }
}


def apt_handler(request):
    if "RTMSDataSvcAptTradeDev" in str(request.url):
        return text_response(APT_XML)
    if "storeListInDong" in str(request.url):
        if "pageNo=1" in str(request.url):
            return json_response(STORE_JSON)
        return json_response({"body": {"totalCount": 1450, "items": []}})
    return json_response({}, 404)


def test_apartment_trades_default_month(client, gateway):
    requests = gateway(apt_handler)
    response = client.get("/v1/realestate/trades", params={"district": "강남구"})
    assert response.status_code == 200
    body = response.json()
    assert body["dataset"] == "apartment"
    assert body["districtCode"] == "11680"
    assert body["district"] == "서울특별시 강남구"
    assert body["month"] == f"{_shift_month(1)[:4]}-{_shift_month(1)[4:]}"
    assert body["total"] == 2
    assert len(body["items"]) == 2
    top = body["items"][0]
    assert top["complex"] == "래미안대치팰리스"
    assert top["priceManwon"] == 3300000
    assert top["priceKrw"] == 3300000 * 10000
    assert top["areaM2"] == 84.5
    assert top["dealDate"] == "2026-11-18"
    assert top["cancelled"] == "O"
    assert top["district"] == "서울특별시 강남구"
    assert body["summary"]["medianPriceManwon"] == 2875000
    assert body["summary"]["maxPriceManwon"] == 3300000
    assert all("RTMSDataSvcAptTradeDev" in str(item.url) for item in requests)


def test_explicit_month_and_limit(client, gateway):
    requests = gateway(apt_handler)
    body = client.get(
        "/v1/realestate/trades",
        params={"district": "11680", "month": "2026-11", "limit": 1},
    ).json()
    assert body["month"] == "2026-11"
    assert len(body["items"]) == 1
    assert body["fetched"] == 2
    assert any("DEAL_YMD=202611" in str(item.url) for item in requests)


def test_invalid_month_and_district(client, gateway):
    gateway(apt_handler)
    assert client.get("/v1/realestate/trades", params={"month": "2026-13"}).status_code == 400
    assert client.get("/v1/realestate/trades", params={"month": "11-2026"}).status_code == 422
    response = client.get("/v1/realestate/trades", params={"district": "없는동"})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_parameter"


def test_commercial_mix(client, gateway):
    gateway(apt_handler)
    body = client.get(
        "/v1/realestate/trades", params={"district": "강남구", "dataset": "commercial"}
    ).json()
    assert body["dataset"] == "commercial"
    assert body["items"] == []
    assert body["month"] is None
    assert body["commercial"]["total"] == 1450
    assert body["commercial"]["sampled"] == 3
    assert body["commercial"]["topIndustries"][0] == {"industry": "커피전문점", "count": 1}
    assert len(body["commercial"]["samples"]) == 3


def test_expected_month_shift_matches_calendar():
    month = _shift_month(1)
    assert len(month) == 6 and month.isdigit()
    today = today_kst()
    assert date(int(month[:4]), int(month[4:]), 1) <= today
