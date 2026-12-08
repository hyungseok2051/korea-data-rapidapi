"""RapidAPI gateway verification.

Rapid's runtime appends ``X-RapidAPI-Proxy-Secret`` to every proxied request.
The value is unique per API and shown in Studio under
``Hub Listing > Gateway > Firewall Settings``. When ``RAPIDAPI_PROXY_SECRET`` is
set on this server, any request without the matching header is refused, so a
subscriber who finds the raw host URL cannot skip RapidAPI billing.

When the variable is unset the check is off — that is the local/testing mode.
"""

from __future__ import annotations

import hmac

from fastapi import Header, HTTPException

from . import config


async def verify_proxy_secret(
    x_rapidapi_proxy_secret: str | None = Header(
        default=None,
        alias="X-RapidAPI-Proxy-Secret",
        description="Injected by the RapidAPI gateway; verified when the server enforces it.",
    ),
) -> None:
    expected = config.rapidapi_proxy_secret()
    if not expected:
        return
    if not x_rapidapi_proxy_secret or not hmac.compare_digest(
        x_rapidapi_proxy_secret, expected
    ):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "forbidden",
                "message": "This API only answers requests that arrive through the RapidAPI gateway.",
                "hint": "Call it through your RapidAPI subscription URL, not the raw host.",
            },
        )
