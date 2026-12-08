"""Export the OpenAPI 3.0.2 document that RapidAPI Studio imports.

Usage::

    python scripts/export_openapi.py            # writes openapi.json
    python scripts/export_openapi.py --check    # fails if openapi.json is stale

The file is byte-for-byte what ``GET /openapi.json`` serves, so what you upload
to Studio is what the deployment runs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.main import app  # noqa: E402

TARGET = ROOT / "openapi.json"


def render() -> str:
    spec = app.openapi()
    return json.dumps(spec, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify openapi.json is current")
    parser.add_argument("--output", default=str(TARGET), help="where to write the spec")
    args = parser.parse_args(argv)

    document = render()
    target = Path(args.output)

    if args.check:
        if not target.is_file():
            print(f"missing {target}; run python scripts/export_openapi.py", file=sys.stderr)
            return 1
        if target.read_text(encoding="utf-8") != document:
            print(f"{target} is stale; re-run python scripts/export_openapi.py", file=sys.stderr)
            return 1
        print(f"{target} is current")
        return 0

    target.write_text(document, encoding="utf-8")
    spec = json.loads(document)
    print(
        f"wrote {target} — OpenAPI {spec['openapi']}, "
        f"{len(spec['paths'])} paths, "
        f"{len(spec.get('components', {}).get('schemas', {}))} schemas"
    )

    try:
        from openapi_spec_validator import validate
    except ImportError:
        return 0
    validate(json.loads(document))
    print("validated against the OpenAPI 3.0 schema")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
