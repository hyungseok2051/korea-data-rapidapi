"""The OpenAPI document must import cleanly into RapidAPI Studio."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.main import app

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_PATHS = {
    "/health",
    "/v1/kpop/charts",
    "/v1/startup/grants",
    "/v1/realestate/trades",
    "/v1/tourism/search",
}


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


@pytest.fixture(scope="module")
def spec():
    return app.openapi()


def test_openapi_version_and_paths(spec):
    assert spec["openapi"] == "3.0.2"
    assert set(spec["paths"]) == EXPECTED_PATHS
    assert spec["info"]["title"] == "Korea Public Data API"
    assert spec["info"]["x-category"] == "Data"


def test_no_openapi_31_only_constructs(spec):
    for node in _walk(spec):
        assert "const" not in node
        node_type = node.get("type")
        if isinstance(node_type, list):
            assert "null" not in node_type
        for variant in node.get("anyOf", []) or []:
            assert not (isinstance(variant, dict) and variant.get("type") == "null")


def test_operations_are_documented(spec):
    for path, operations in spec["paths"].items():
        for method, operation in operations.items():
            assert operation.get("summary"), f"{method} {path} has no summary"
            assert operation.get("tags"), f"{method} {path} has no tag"
            assert "200" in operation["responses"], f"{method} {path} has no 200 response"
            assert operation["operationId"], f"{method} {path} has no operationId"


def test_query_parameters_are_typed(spec):
    params = {item["name"]: item for item in spec["paths"]["/v1/kpop/charts"]["get"]["parameters"]}
    assert params["limit"]["schema"]["type"] == "integer"
    assert params["limit"]["schema"]["default"] == 10
    assert params["type"]["schema"]["enum"] == ["songs", "albums"]

    realestate = {
        item["name"]: item
        for item in spec["paths"]["/v1/realestate/trades"]["get"]["parameters"]
    }
    assert realestate["month"]["schema"]["pattern"] == r"^\d{4}-?\d{2}$"
    assert realestate["dataset"]["schema"]["enum"] == ["apartment", "commercial"]


def test_spec_passes_openapi_30_validation(spec):
    openapi_spec_validator = pytest.importorskip("openapi_spec_validator")
    openapi_spec_validator.validate(json.loads(json.dumps(spec)))


def test_exported_file_matches_the_running_app(spec):
    target = ROOT / "openapi.json"
    assert target.is_file(), "run python scripts/export_openapi.py"
    on_disk = json.loads(target.read_text(encoding="utf-8"))
    assert on_disk == json.loads(json.dumps(spec))
