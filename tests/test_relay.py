"""Internal data.go.kr relay: closed without the shared secret, transparent with it.

The korea-data-mcp host runs where apis.data.go.kr is unreachable; it borrows
this server's Singapore route through /internal/data-go-kr/<path>. RapidAPI
subscribers must never be able to use it, and normal /v1 traffic must stay
unchanged.
"""

from __future__ import annotations

import pytest

from .conftest import json_response, text_response

SECRET = "relay-secret-for-tests-0123456789abcdef"
PORTAL_KEY = "test-portal-key"


@pytest.fixture
def portal(gateway):
    """Fake data.go.kr that answers 200 with a small XML body."""

    def handler(request):
        if request.url.path.endswith("/boom"):
            return text_response("upstream exploded", status=500)
        return text_response("<response><header><resultCode>00</resultCode></header></response>")

    return gateway(handler)


def test_relay_closed_when_secret_not_configured(client, monkeypatch, portal):
    """Fail closed: an unset MCP_RELAY_SECRET must not open the relay."""
    monkeypatch.delenv("MCP_RELAY_SECRET", raising=False)
    monkeypatch.setenv("DATA_GO_KR_API_KEY", PORTAL_KEY)

    response = client.get(
        "/internal/data-go-kr/B552735/kisedKstartupService02/getAnnouncementInformation02"
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert portal == []


def test_relay_requires_the_secret_header(client, monkeypatch, portal):
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    monkeypatch.setenv("DATA_GO_KR_API_KEY", PORTAL_KEY)

    missing = client.get("/internal/data-go-kr/B552735/kisedKstartupService02/x")
    assert missing.status_code == 403

    wrong = client.get(
        "/internal/data-go-kr/B552735/kisedKstartupService02/x",
        headers={"X-MCP-Relay-Secret": "nope"},
    )
    assert wrong.status_code == 403
    assert portal == []


def test_relay_forwards_path_query_and_injects_the_key(client, monkeypatch, portal):
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    monkeypatch.setenv("DATA_GO_KR_API_KEY", PORTAL_KEY)

    response = client.get(
        "/internal/data-go-kr/B552735/kisedKstartupService02/getAnnouncementInformation02"
        "?page=2&perPage=100&returnType=json",
        headers={"X-MCP-Relay-Secret": SECRET},
    )

    assert response.status_code == 200
    assert "resultCode" in response.text
    assert len(portal) == 1
    sent = portal[0]
    assert sent.method == "GET"
    assert sent.url.scheme == "https"
    assert sent.url.host == "apis.data.go.kr"
    assert sent.url.path == "/B552735/kisedKstartupService02/getAnnouncementInformation02"
    query = dict(sent.url.params)
    assert query["serviceKey"] == PORTAL_KEY
    assert query["page"] == "2"
    assert query["perPage"] == "100"
    assert query["returnType"] == "json"


def test_relay_replaces_an_empty_key_but_keeps_a_callers_key(client, monkeypatch, portal):
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    monkeypatch.setenv("DATA_GO_KR_API_KEY", PORTAL_KEY)

    client.get(
        "/internal/data-go-kr/1421000/bizinfo/pblancBsnsService?serviceKey=&pageNo=1",
        headers={"X-MCP-Relay-Secret": SECRET},
    )
    assert dict(portal[0].url.params)["serviceKey"] == PORTAL_KEY

    client.get(
        "/internal/data-go-kr/1421000/bizinfo/pblancBsnsService?serviceKey=caller-key",
        headers={"X-MCP-Relay-Secret": SECRET},
    )
    assert dict(portal[1].url.params)["serviceKey"] == "caller-key"


def test_relay_passes_upstream_status_through(client, monkeypatch, portal):
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    monkeypatch.setenv("DATA_GO_KR_API_KEY", PORTAL_KEY)

    response = client.get(
        "/internal/data-go-kr/B552735/boom", headers={"X-MCP-Relay-Secret": SECRET}
    )
    assert response.status_code == 500
    assert "upstream exploded" in response.text


def test_relay_post_forwards_body(client, monkeypatch, portal):
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    monkeypatch.setenv("DATA_GO_KR_API_KEY", PORTAL_KEY)

    response = client.post(
        "/internal/data-go-kr/B553077/api/open/sdsc2/storeListInDong?pageNo=1",
        headers={"X-MCP-Relay-Secret": SECRET, "Content-Type": "application/json"},
        content=b'{"pageNo": 1}',
    )
    assert response.status_code == 200
    assert portal[0].method == "POST"
    assert portal[0].content == b'{"pageNo": 1}'


def test_relay_scrubs_the_key_from_upstream_bodies(client, gateway, monkeypatch):
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    monkeypatch.setenv("DATA_GO_KR_API_KEY", PORTAL_KEY)
    gateway(
        lambda request: text_response(
            f"<error>bad request serviceKey={PORTAL_KEY}</error>", status=400
        )
    )

    response = client.get(
        "/internal/data-go-kr/B552735/x", headers={"X-MCP-Relay-Secret": SECRET}
    )
    assert response.status_code == 400
    assert PORTAL_KEY not in response.text
    assert "serviceKey=***" in response.text


def test_relay_needs_a_portal_key(client, monkeypatch, portal):
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    monkeypatch.setenv("DATA_GO_KR_API_KEY", "")

    response = client.get(
        "/internal/data-go-kr/B552735/x", headers={"X-MCP-Relay-Secret": SECRET}
    )
    assert response.status_code == 503
    assert portal == []


def test_v1_still_refuses_without_the_rapidapi_secret(client, monkeypatch, portal):
    """The relay must not weaken the public surface RapidAPI protects."""
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    monkeypatch.setenv("RAPIDAPI_PROXY_SECRET", "rapid-secret")
    monkeypatch.setenv("DATA_GO_KR_API_KEY", PORTAL_KEY)

    assert client.get("/v1/kpop/charts").status_code == 403
    assert (
        client.get(
            "/v1/kpop/charts", headers={"X-RapidAPI-Proxy-Secret": "rapid-secret"}
        ).status_code
        in {200, 502, 504}
    )


def test_relay_is_not_in_the_rapidapi_openapi_document(client, monkeypatch):
    monkeypatch.setenv("MCP_RELAY_SECRET", SECRET)
    document = client.get("/openapi.json").json()
    assert not any("internal" in path for path in document["paths"])
