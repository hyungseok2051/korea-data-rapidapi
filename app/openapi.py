"""OpenAPI document for RapidAPI Studio.

FastAPI emits OpenAPI 3.1, whose nullable fields look like
``{"anyOf": [{"type": "string"}, {"type": "null"}]}``. RapidAPI's importer is
documented for OpenAPI 3.0.x, where nullability is expressed as
``nullable: true``. :func:`to_openapi_30` rewrites those constructs so the same
document works on both sides, and /openapi.json serves exactly the file that is
uploaded to Studio.
"""

from __future__ import annotations

import copy
from typing import Any

from . import config

RAPID_DESCRIPTION_WITH_ENDPOINTS = """\
Official Korean public data as a REST API — four feeds, one key, no scraping.

| Endpoint | What you get | Upstream |
| --- | --- | --- |
| `GET /v1/kpop/charts` | Apple Music Korea most-played songs/albums, K-Pop filter | Apple Marketing Tools RSS (no key) |
| `GET /v1/startup/grants` | K-Startup + 기업마당 grant announcements with deadlines | data.go.kr 15125364, 15157820 |
| `GET /v1/realestate/trades` | Apartment sale prices or the local shop mix by district | data.go.kr 15126468, 15012005 |
| `GET /v1/tourism/search` | English attractions, festivals, food, lodging | data.go.kr 15101753 |
| `GET /health` | Liveness probe for the host and the RapidAPI health check | — |

Every response carries `attribution` (the official source and its 공공누리
licence) and `fetchedAt` (KST). Responses are cached in memory for 5–15 minutes;
`X-Cache: HIT` marks a cached answer. Upstream calls are bounded to a 10-second
budget, so a slow portal returns a clean 504 instead of hanging.

Amounts are KRW (`priceManwon` is 만원, `priceKrw` is 원). Districts accept a
name (`강남구`) or a 5-digit 법정동 code (`11680`).
"""


def _convert_nodes(node: Any) -> None:
    """Rewrite 3.1-only schema keywords in place."""
    if isinstance(node, list):
        for child in node:
            _convert_nodes(child)
        return
    if not isinstance(node, dict):
        return

    # {"anyOf": [{...}, {"type": "null"}]}  ->  {... , "nullable": true}
    variants = node.get("anyOf")
    if isinstance(variants, list):
        non_null = [
            variant
            for variant in variants
            if not (isinstance(variant, dict) and variant.get("type") == "null")
        ]
        if len(non_null) != len(variants):
            node.pop("anyOf", None)
            if len(non_null) == 1 and isinstance(non_null[0], dict):
                for key, value in non_null[0].items():
                    node.setdefault(key, value)
            elif non_null:
                node["anyOf"] = non_null
            node["nullable"] = True

    # {"type": ["string", "null"]}  ->  {"type": "string", "nullable": true}
    node_type = node.get("type")
    if isinstance(node_type, list):
        types = [value for value in node_type if value != "null"]
        if "null" in node_type:
            node["nullable"] = True
        if len(types) == 1:
            node["type"] = types[0]
        elif types:
            node["type"] = types
        else:
            node.pop("type", None)

    # 3.1 "const" -> 3.0 enum with one value
    if "const" in node and "enum" not in node:
        node["enum"] = [node.pop("const")]

    # 3.1 schema-level "examples": [...] -> 3.0 "example": ...
    examples = node.get("examples")
    if isinstance(examples, list) and examples and "example" not in node:
        node["example"] = examples[0]
        node.pop("examples", None)

    # 3.1 numeric exclusive bounds -> 3.0 boolean flags
    for keyword, limit in (
        ("exclusiveMinimum", "minimum"),
        ("exclusiveMaximum", "maximum"),
    ):
        value = node.get(keyword)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            node.setdefault(limit, value)
            node[keyword] = True

    for value in list(node.values()):
        _convert_nodes(value)


def to_openapi_30(spec: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of ``spec`` that imports cleanly as OpenAPI 3.0.2."""
    document = copy.deepcopy(spec)
    document["openapi"] = "3.0.2"
    info = document.setdefault("info", {})
    info.setdefault("title", config.SERVICE_NAME)
    info.setdefault("version", config.SERVICE_VERSION)
    info.setdefault("x-category", "Data")
    info.setdefault("termsOfService", "https://www.data.go.kr/ugs/selectPublicDataUseGuideView.do")
    _convert_nodes(document)
    return document
